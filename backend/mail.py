"""Owner-gated outbound email; credentials stay encrypted on the local server."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import secrets
import smtplib
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path

from cryptography.fernet import Fernet

from . import access

EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$")
MAX_ATTACHMENT = 25 * 1024 * 1024
MAX_DOCS = 20


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _cipher() -> Fernet:
    key = os.getenv("CORAL_MAIL_KEY", "")
    if not key:
        raise ValueError("CORAL_MAIL_KEY를 서버에 설정해야 합니다.")
    try:
        return Fernet(key.encode())
    except (ValueError, TypeError) as exc:
        raise ValueError("CORAL_MAIL_KEY 형식을 확인해 주세요.") from exc


def owner_email() -> str:
    owner = os.getenv("CORAL_MAIL_OWNER_EMAIL", "").strip().casefold()
    if os.getenv("CORAL_MAIL_ENABLED", "0") != "1" or not access.required() or not EMAIL.fullmatch(owner):
        raise PermissionError("메일 기능에는 소유자 전용 Cloudflare Access 구성이 필요합니다.")
    _cipher()
    return owner


def validate_email(value: str) -> str:
    value = str(value or "").strip()
    if len(value) > 254 or not EMAIL.fullmatch(value) or any(c in value for c in "\r\n"):
        raise ValueError("이메일 주소를 확인해 주세요.")
    return value


def init_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS mail_connections (
            owner TEXT NOT NULL, provider TEXT NOT NULL, address TEXT NOT NULL,
            credentials_encrypted BLOB NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            PRIMARY KEY(owner,provider)
        );
        CREATE TABLE IF NOT EXISTS mail_oauth_states (
            state_hash TEXT PRIMARY KEY, owner TEXT NOT NULL, verifier_encrypted BLOB NOT NULL,
            expires_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS mail_send_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT NOT NULL, provider TEXT NOT NULL,
            sender TEXT NOT NULL, recipient TEXT NOT NULL, cc TEXT NOT NULL DEFAULT '',
            subject TEXT NOT NULL, body TEXT NOT NULL, document_ids_json TEXT NOT NULL,
            include_analysis INTEGER NOT NULL DEFAULT 0, request_id TEXT NOT NULL UNIQUE,
            status TEXT NOT NULL, provider_id TEXT NOT NULL DEFAULT '', error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS ix_mail_owner ON mail_send_history(owner, id DESC);
    """)


def _save_connection(store, owner: str, provider: str, address: str, credentials: dict) -> None:
    encrypted = _cipher().encrypt(json.dumps(credentials).encode())
    with store.lock, store.db() as con:
        con.execute("""INSERT INTO mail_connections(owner,provider,address,credentials_encrypted,created_at,updated_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(owner,provider) DO UPDATE SET address=excluded.address,
            credentials_encrypted=excluded.credentials_encrypted,updated_at=excluded.updated_at""",
            (owner, provider, address, encrypted, _now(), _now()))


def status(store, owner: str) -> dict:
    with store.db() as con:
        rows = con.execute("SELECT provider,address,updated_at FROM mail_connections WHERE owner=?", (owner,)).fetchall()
    return {"enabled": True, "connections": [dict(row) for row in rows], "max_attachment_mb": MAX_ATTACHMENT // 1024 // 1024}


def connect_naver(store, owner: str, address: str, app_password: str) -> dict:
    address = validate_email(address)
    if not address.casefold().endswith("@naver.com"):
        raise ValueError("네이버 메일 주소를 입력해 주세요.")
    if not app_password or len(app_password) > 200 or any(c in app_password for c in "\r\n"):
        raise ValueError("네이버 애플리케이션 비밀번호를 확인해 주세요.")
    _save_connection(store, owner, "naver", address, {"app_password": app_password})
    return {"provider": "naver", "address": address, "connected": True}


def gmail_start(store, owner: str) -> str:
    client_id = os.getenv("CORAL_GMAIL_CLIENT_ID", "")
    redirect = os.getenv("CORAL_GMAIL_REDIRECT_URI", "")
    if not client_id or not os.getenv("CORAL_GMAIL_CLIENT_SECRET") or not redirect.startswith("https://"):
        raise ValueError("Gmail OAuth 클라이언트 ID, 시크릿과 HTTPS 리디렉션 URI가 필요합니다.")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    expires = (datetime.now(timezone.utc) + timedelta(minutes=10)).isoformat(timespec="seconds")
    with store.lock, store.db() as con:
        con.execute("DELETE FROM mail_oauth_states WHERE expires_at<?", (_now(),))
        con.execute("INSERT INTO mail_oauth_states VALUES (?,?,?,?)",
                    (hashlib.sha256(state.encode()).hexdigest(), owner, _cipher().encrypt(verifier.encode()), expires))
    params = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code",
              "scope": "https://www.googleapis.com/auth/gmail.send openid email", "access_type": "offline",
              "prompt": "consent", "state": state, "code_challenge": challenge, "code_challenge_method": "S256"}
    return "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(params)


def _oauth_request(url: str, values: dict) -> dict:
    request = urllib.request.Request(url, urllib.parse.urlencode(values).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read(20000))


def gmail_callback(store, owner: str, state: str, code: str) -> dict:
    if not state or not code or len(state) > 200 or len(code) > 4096:
        raise ValueError("Gmail 인증 응답을 확인해 주세요.")
    with store.lock, store.db() as con:
        row = con.execute("SELECT * FROM mail_oauth_states WHERE state_hash=? AND owner=?",
                          (hashlib.sha256(state.encode()).hexdigest(), owner)).fetchone()
        if not row or row["expires_at"] < _now():
            raise ValueError("Gmail 인증 상태가 만료되었거나 일치하지 않습니다.")
        con.execute("DELETE FROM mail_oauth_states WHERE state_hash=?", (row["state_hash"],))
    verifier = _cipher().decrypt(row["verifier_encrypted"]).decode()
    response = _oauth_request("https://oauth2.googleapis.com/token", {
        "code": code, "client_id": os.getenv("CORAL_GMAIL_CLIENT_ID", ""),
        "client_secret": os.getenv("CORAL_GMAIL_CLIENT_SECRET", ""),
        "redirect_uri": os.getenv("CORAL_GMAIL_REDIRECT_URI", ""),
        "grant_type": "authorization_code", "code_verifier": verifier})
    if not response.get("refresh_token") or not response.get("access_token"):
        raise ValueError("Gmail 재인증 토큰을 받지 못했습니다. 동의 화면 설정을 확인해 주세요.")
    if not response.get("id_token"):
        raise ValueError("Gmail 계정 주소를 확인할 수 없습니다.")
    token_url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": response["id_token"]})
    with urllib.request.urlopen(token_url, timeout=15) as check:
        identity = json.loads(check.read(20000))
    if identity.get("aud") != os.getenv("CORAL_GMAIL_CLIENT_ID") or str(identity.get("email_verified", "")).lower() != "true":
        raise ValueError("Gmail 계정 검증에 실패했습니다.")
    address = validate_email(identity.get("email"))
    _save_connection(store, owner, "gmail", address, {"refresh_token": response["refresh_token"]})
    return {"provider": "gmail", "address": address, "connected": True}


def disconnect(store, owner: str, provider: str) -> dict:
    if provider not in {"gmail", "naver"}:
        raise ValueError("메일 서비스를 확인해 주세요.")
    with store.lock, store.db() as con:
        row = con.execute("SELECT credentials_encrypted FROM mail_connections WHERE owner=? AND provider=?", (owner, provider)).fetchone()
        con.execute("DELETE FROM mail_connections WHERE owner=? AND provider=?", (owner, provider))
    if provider == "gmail" and row:
        try:
            token = json.loads(_cipher().decrypt(row["credentials_encrypted"]))["refresh_token"]
            _oauth_request("https://oauth2.googleapis.com/revoke", {"token": token})
        except Exception:
            pass  # Local token is removed even if Google is temporarily unavailable.
    return {"disconnected": True}


def test_connection(store, owner: str, provider: str) -> dict:
    if provider not in PROVIDERS:
        raise ValueError("메일 서비스를 확인해 주세요.")
    with store.db() as con:
        row = con.execute("SELECT * FROM mail_connections WHERE owner=? AND provider=?", (owner, provider)).fetchone()
    if not row:
        raise ValueError("메일 계정을 먼저 연결해 주세요.")
    credentials = json.loads(_cipher().decrypt(row["credentials_encrypted"]))
    try:
        if provider == "naver":
            with smtplib.SMTP_SSL("smtp.naver.com", 465, timeout=20) as smtp:
                smtp.login(row["address"], credentials["app_password"])
        else:
            result = _oauth_request("https://oauth2.googleapis.com/token", {
                "client_id": os.getenv("CORAL_GMAIL_CLIENT_ID", ""),
                "client_secret": os.getenv("CORAL_GMAIL_CLIENT_SECRET", ""),
                "refresh_token": credentials["refresh_token"], "grant_type": "refresh_token"})
            if not result.get("access_token"):
                raise ValueError("Gmail 액세스 토큰을 받지 못했습니다.")
    except Exception as exc:
        raise ValueError("메일 계정 연결 테스트에 실패했습니다. 서비스 설정과 인증을 확인해 주세요.") from exc
    return {"provider": provider, "connected": True, "message": "계정 인증 성공 · 메일은 발송하지 않았습니다."}


def queue_send(store, owner: str, body: dict) -> dict:
    provider = str(body.get("provider") or "")
    recipient = validate_email(body.get("recipient"))
    cc = validate_email(body["cc"]) if body.get("cc") else ""
    subject = str(body.get("subject") or "").strip()
    message = str(body.get("body") or "").strip()
    request_id = str(body.get("request_id") or "")
    if provider not in {"gmail", "naver"} or not subject or len(subject) > 200 or any(c in subject for c in "\r\n"):
        raise ValueError("발신 서비스와 메일 제목을 확인해 주세요.")
    if len(message) > 10000 or any(c in message for c in "\x00"):
        raise ValueError("메일 본문을 확인해 주세요.")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", request_id):
        raise ValueError("중복 발송 방지 요청 번호가 필요합니다.")
    try:
        ids = list(dict.fromkeys(int(value) for value in body.get("document_ids") or []))
    except (TypeError, ValueError) as exc:
        raise ValueError("공유 문서 목록을 확인해 주세요.") from exc
    if not ids or len(ids) > MAX_DOCS:
        raise ValueError("한 번에 1~20개 자료를 선택해 주세요.")
    with store.lock, store.db() as con:
        existing = con.execute("SELECT id,status FROM mail_send_history WHERE request_id=? AND owner=?", (request_id, owner)).fetchone()
        if existing:
            return dict(existing)
        connection = con.execute("SELECT address FROM mail_connections WHERE owner=? AND provider=?", (owner, provider)).fetchone()
        if not connection:
            raise ValueError("발신 메일 계정을 먼저 연결해 주세요.")
        count = con.execute("SELECT COUNT(*) FROM documents WHERE deleted_at IS NULL AND id IN (" + ",".join("?" for _ in ids) + ")", ids).fetchone()[0]
        if count != len(ids):
            raise ValueError("공유할 수 없는 문서가 포함되어 있습니다.")
        hour_ago = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
        sent = con.execute("SELECT COUNT(*) FROM mail_send_history WHERE owner=? AND created_at>? AND status IN ('queued','processing','accepted')", (owner, hour_ago)).fetchone()[0]
        if sent >= 10:
            raise ValueError("한 시간에 최대 10건을 보낼 수 있습니다.")
        cursor = con.execute("""INSERT INTO mail_send_history
            (owner,provider,sender,recipient,cc,subject,body,document_ids_json,include_analysis,request_id,status,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?, 'queued',?,?)""",
            (owner, provider, connection["address"], recipient, cc, subject, message,
             json.dumps(ids), bool(body.get("include_analysis")), request_id, _now(), _now()))
        return {"id": cursor.lastrowid, "status": "queued"}


def history(store, owner: str) -> list[dict]:
    with store.db() as con:
        rows = con.execute("""SELECT id,provider,sender,recipient,cc,subject,document_ids_json,status,
            provider_id,error,created_at,updated_at FROM mail_send_history WHERE owner=? ORDER BY id DESC LIMIT 50""", (owner,)).fetchall()
    return [{**dict(row), "document_ids": json.loads(row["document_ids_json"])} for row in rows]


def _package(store, ids: list[int], include_analysis: bool) -> bytes:
    with store.db() as con:
        rows = [dict(row) for row in con.execute("SELECT id,original_name,original_path,summary FROM documents WHERE deleted_at IS NULL AND id IN (" + ",".join("?" for _ in ids) + ")", ids)]
        insights = {row["document_id"]: dict(row) for row in con.execute("SELECT document_id,words_json FROM document_insights WHERE document_id IN (" + ",".join("?" for _ in ids) + ")", ids)} if include_analysis else {}
    by_id = {row["id"]: row for row in rows}
    if len(by_id) != len(ids):
        raise ValueError("발송 대기 중 일부 원본이 삭제되었습니다.")
    memory = io.BytesIO()
    with zipfile.ZipFile(memory, "w", zipfile.ZIP_DEFLATED, compresslevel=3, allowZip64=True) as archive:
        metadata = []
        for doc_id in ids:
            row = by_id[doc_id]
            path = Path(row["original_path"])
            if not path.is_file():
                raise ValueError("원본 파일을 찾지 못했습니다.")
            if path.stat().st_size > MAX_ATTACHMENT:
                raise ValueError("원본 파일이 25MB를 넘습니다. 작은 파일을 선택해 주세요.")
            name = f"원본자료/{doc_id}_{Path(row['original_name']).name}"
            archive.write(path, name)
            metadata.append({"document_id": doc_id, "name": row["original_name"]})
            if include_analysis:
                archive.writestr(f"AI분석자료/{doc_id}_요약.txt", row["summary"])
                archive.writestr(f"AI분석자료/{doc_id}_단어빈도.json", insights.get(doc_id, {}).get("words_json", "{}"))
            if memory.tell() > MAX_ATTACHMENT:
                raise ValueError("첨부 ZIP이 25MB를 넘습니다. 문서를 나누어 보내 주세요.")
        archive.writestr("coral_metadata.json", json.dumps({"documents": metadata}, ensure_ascii=False))
    result = memory.getvalue()
    if len(result) > MAX_ATTACHMENT:
        raise ValueError("첨부 ZIP이 25MB를 넘습니다. 문서를 나누어 보내 주세요.")
    return result


class NaverMailProvider:
    @staticmethod
    def send(sender: str, secret: dict, message: EmailMessage, recipient: str, cc: str) -> str:
        with smtplib.SMTP_SSL("smtp.naver.com", 465, timeout=20) as smtp:
            smtp.login(sender, secret["app_password"])
            smtp.send_message(message, from_addr=sender, to_addrs=[recipient] + ([cc] if cc else []))
        return message["Message-ID"] or "smtp-accepted"


class GmailProvider:
    @staticmethod
    def send(sender: str, secret: dict, message: EmailMessage, recipient: str, cc: str) -> str:
        token = _oauth_request("https://oauth2.googleapis.com/token", {
            "client_id": os.getenv("CORAL_GMAIL_CLIENT_ID", ""),
            "client_secret": os.getenv("CORAL_GMAIL_CLIENT_SECRET", ""),
            "refresh_token": secret["refresh_token"], "grant_type": "refresh_token"})
        raw = base64.urlsafe_b64encode(message.as_bytes()).rstrip(b"=").decode()
        request = urllib.request.Request("https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
            json.dumps({"raw": raw}).encode(), headers={"Authorization": "Bearer " + token["access_token"],
            "Content-Type": "application/json", "Accept": "application/json"})
        with urllib.request.urlopen(request, timeout=25) as response:
            return json.loads(response.read(20000)).get("id", "gmail-accepted")


PROVIDERS = {"naver": NaverMailProvider, "gmail": GmailProvider}


def process_next(store) -> bool:
    try:
        owner_email()
    except (PermissionError, ValueError):
        return False
    with store.lock, store.db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM mail_send_history WHERE status='queued' ORDER BY id LIMIT 1").fetchone()
        if not row:
            return False
        job = dict(row)
        con.execute("UPDATE mail_send_history SET status='processing',updated_at=? WHERE id=?", (_now(), job["id"]))
        connection = con.execute("SELECT * FROM mail_connections WHERE owner=? AND provider=?", (job["owner"], job["provider"])).fetchone()
    try:
        if not connection or job["owner"] != owner_email():
            raise ValueError("연결된 소유자 메일 계정이 없습니다.")
        credentials = json.loads(_cipher().decrypt(connection["credentials_encrypted"]))
        package = _package(store, json.loads(job["document_ids_json"]), bool(job["include_analysis"]))
        message = EmailMessage()
        message["From"] = job["sender"]; message["To"] = job["recipient"]
        if job["cc"]: message["Cc"] = job["cc"]
        message["Subject"] = job["subject"]
        message.set_content(job["body"] or "CORAL에서 공유한 자료입니다.")
        message.add_attachment(package, maintype="application", subtype="zip", filename="CORAL_자료.zip")
        provider_id = PROVIDERS[job["provider"]].send(job["sender"], credentials, message, job["recipient"], job["cc"])
        with store.db() as con:
            con.execute("UPDATE mail_send_history SET status='accepted',provider_id=?,updated_at=? WHERE id=?",
                        (provider_id, _now(), job["id"]))
    except Exception as exc:
        # Keep credentials, tokens and raw provider responses out of history and HTTP output.
        reason = str(exc) if isinstance(exc, ValueError) else "메일 서비스 연결 또는 발송에 실패했습니다. 계정 연결을 확인해 주세요."
        with store.db() as con:
            con.execute("UPDATE mail_send_history SET status='failed',error=?,updated_at=? WHERE id=?",
                        (reason[:240], _now(), job["id"]))
    return True
