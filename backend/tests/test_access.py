import base64
import io
import json
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend import access


def encoded(value):
    payload = json.dumps(value, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode()


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict("os.environ", {"CF_ACCESS_TEAM": "my-team", "CF_ACCESS_AUD": "archive-app"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        numbers = self.private.public_key().public_numbers()
        self.key = {
            "kid": "test-key", "kty": "RSA",
            "n": base64.urlsafe_b64encode(numbers.n.to_bytes(256, "big")).rstrip(b"=").decode(),
            "e": base64.urlsafe_b64encode(numbers.e.to_bytes(3, "big")).rstrip(b"=").decode(),
        }

    def token(self, **changes):
        claims = {"iss": "https://my-team.cloudflareaccess.com", "aud": ["archive-app"], "exp": time.time() + 60}
        claims.update(changes)
        message = f'{encoded({"alg": "RS256", "kid": "test-key"})}.{encoded(claims)}'
        signature = self.private.sign(message.encode(), padding.PKCS1v15(), hashes.SHA256())
        return message + "." + base64.urlsafe_b64encode(signature).rstrip(b"=").decode()

    def test_valid_token_and_rejected_claims(self):
        with patch.object(access, "_get_key", return_value=self.key):
            self.assertTrue(access.verify(self.token()))
            self.assertFalse(access.verify(self.token(aud=["other-app"])))
            self.assertFalse(access.verify(self.token(exp=time.time() - 1)))
            self.assertFalse(access.verify(self.token(nbf=time.time() + 60)))
            self.assertFalse(access.verify(self.token(iss="https://other.cloudflareaccess.com")))
            self.assertFalse(access.verify(self.token()[:-4] + "xxxx"))
            self.assertFalse(access.verify(None))

    def test_rejects_invalid_team_configuration(self):
        with patch.dict("os.environ", {"CF_ACCESS_TEAM": "evil.example.com"}):
            with self.assertRaises(ValueError):
                access.configuration()

    def test_fetches_and_caches_team_signing_key(self):
        response = io.BytesIO(json.dumps({"keys": [self.key]}).encode())
        with patch.object(access, "_keys", {}), patch.object(access, "_keys_until", 0), patch.object(access.urllib.request, "urlopen", return_value=response) as fetch:
            self.assertTrue(access.verify(self.token()))
            self.assertTrue(access.verify(self.token()))
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.args[0].full_url, "https://my-team.cloudflareaccess.com/cdn-cgi/access/certs")
