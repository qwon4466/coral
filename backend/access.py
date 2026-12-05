"""Validate Cloudflare Access application tokens for remote deployment."""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import threading
import time
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa


_keys: dict[str, dict] = {}
_keys_until = 0.0
_lock = threading.Lock()


def required() -> bool:
    return os.getenv("ARCHIVE_REQUIRE_CF_ACCESS") == "1"


def configuration() -> tuple[str, str]:
    team = os.getenv("CF_ACCESS_TEAM", "").strip().lower()
    audience = os.getenv("CF_ACCESS_AUD", "").strip()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", team) or not audience:
        raise ValueError("CF_ACCESS_TEAM과 CF_ACCESS_AUD를 설정해야 합니다.")
    return f"https://{team}.cloudflareaccess.com", audience


def public_origin() -> str:
    hostname = os.getenv("ARCHIVE_PUBLIC_HOSTNAME", "").strip().lower()
    if not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}", hostname):
        raise ValueError("ARCHIVE_PUBLIC_HOSTNAME을 설정해야 합니다.")
    return f"https://{hostname}"


def _decoded(segment: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", segment):
        raise ValueError("잘못된 토큰 인코딩")
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _get_key(issuer: str, kid: str) -> dict:
    global _keys, _keys_until
    with _lock:
        if kid in _keys and time.time() < _keys_until:
            return _keys[kid]
        request = urllib.request.Request(f"{issuer}/cdn-cgi/access/certs", headers={"Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.loads(response.read(1_000_001))
        if not isinstance(data, dict) or not isinstance(data.get("keys"), list):
            raise ValueError("Access 공개키 응답 오류")
        _keys = {key["kid"]: key for key in data["keys"] if isinstance(key, dict) and isinstance(key.get("kid"), str)}
        _keys_until = time.time() + 3600
        if kid not in _keys:
            raise ValueError("Access 서명 키를 찾지 못했습니다.")
        return _keys[kid]


def verify(token: str | None) -> bool:
    """Fail closed on any missing, malformed, expired, or untrusted token."""
    try:
        issuer, audience = configuration()
        if not token or len(token) > 16000:
            return False
        parts = token.split(".")
        if len(parts) != 3:
            return False
        header = json.loads(_decoded(parts[0]))
        claims = json.loads(_decoded(parts[1]))
        if not isinstance(header, dict) or header.get("alg") != "RS256":
            return False
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid or len(kid) > 256:
            return False
        if not isinstance(claims, dict) or claims.get("iss") != issuer:
            return False
        aud = claims.get("aud")
        if audience not in (aud if isinstance(aud, list) else [aud]):
            return False
        now = time.time()
        if not isinstance(claims.get("exp"), (int, float)) or now >= claims["exp"]:
            return False
        if "nbf" in claims and (not isinstance(claims["nbf"], (int, float)) or now < claims["nbf"]):
            return False
        key = _get_key(issuer, kid)
        if key.get("kty") != "RSA":
            return False
        modulus = int.from_bytes(_decoded(key["n"]), "big")
        exponent = int.from_bytes(_decoded(key["e"]), "big")
        public_key = rsa.RSAPublicNumbers(exponent, modulus).public_key()
        public_key.verify(_decoded(parts[2]), f"{parts[0]}.{parts[1]}".encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
        return True
    except (ValueError, TypeError, KeyError, OverflowError, InvalidSignature, OSError, UnicodeDecodeError, binascii.Error):
        return False


def identity(token: str | None) -> str | None:
    """Return the signed Access email only after full JWT verification."""
    if not verify(token):
        return None
    try:
        claims = json.loads(_decoded(token.split(".")[1]))
        email = claims.get("email")
        return email.casefold() if isinstance(email, str) and email else None
    except (ValueError, TypeError, IndexError, UnicodeDecodeError, binascii.Error):
        return None
