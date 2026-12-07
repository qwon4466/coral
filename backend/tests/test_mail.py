import io
import json
import os
import tempfile
import unittest
import urllib.parse
import zipfile
from unittest.mock import patch

from cryptography.fernet import Fernet

from backend import mail
from backend.store import ArchiveStore


class MailTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ArchiveStore(self.temp.name)
        self.owner = 'owner@example.com'

    def tearDown(self):
        self.temp.cleanup()

    def test_encrypted_connection_idempotent_queue_and_zip_send(self):
        env = {'CORAL_MAIL_ENABLED': '1', 'CORAL_MAIL_OWNER_EMAIL': self.owner,
               'CORAL_MAIL_KEY': Fernet.generate_key().decode()}
        with patch.dict(os.environ, env), patch.object(mail.access, 'required', return_value=True):
            doc_id = self.store.add_text('강의자료', '본문에서 네트워크 보안을 설명한다.')['id']
            self.store.process_next()
            mail.connect_naver(self.store, self.owner, 'owner@naver.com', 'test-app-password')
            with self.store.db() as con:
                encrypted = con.execute('SELECT credentials_encrypted FROM mail_connections').fetchone()[0]
            self.assertNotIn(b'test-app-password', encrypted)
            payload = {'provider': 'naver', 'recipient': 'friend@gmail.com', 'subject': '자료 공유',
                       'body': '강의자료입니다.', 'document_ids': [doc_id],
                       'request_id': '11111111-1111-4111-8111-111111111111', 'include_analysis': True}
            queued = mail.queue_send(self.store, self.owner, payload)
            self.assertEqual(mail.queue_send(self.store, self.owner, payload)['id'], queued['id'])
            captured = []
            def send(sender, secret, message, recipient, cc):
                captured.append((sender, secret, recipient, message))
                return 'mock-provider-id'
            with patch.object(mail.NaverMailProvider, 'send', side_effect=send):
                self.assertTrue(mail.process_next(self.store))
            history = mail.history(self.store, self.owner)
            self.assertEqual(history[0]['status'], 'accepted')
            self.assertEqual(captured[0][2], 'friend@gmail.com')
            attachment = next(part for part in captured[0][3].iter_attachments())
            with zipfile.ZipFile(io.BytesIO(attachment.get_payload(decode=True))) as archive:
                self.assertIn(f'원본자료/{doc_id}_강의자료.txt', archive.namelist())
                self.assertIn(f'AI분석자료/{doc_id}_요약.txt', archive.namelist())
                self.assertEqual(json.loads(archive.read('coral_metadata.json'))['documents'][0]['document_id'], doc_id)

    def test_no_owner_access_and_header_injection_rejected(self):
        with self.assertRaises(PermissionError):
            mail.owner_email()
        with self.assertRaises(ValueError):
            mail.validate_email('victim@example.com\r\nBcc: attacker@example.com')

    def test_attachment_limit_allows_more_than_old_12mb_and_rejects_oversize(self):
        doc_id = self.store.add_file('large.bin', os.urandom(13 * 1024 * 1024))['id']
        package = mail._package(self.store, [doc_id], False)
        self.assertGreater(len(package), 12 * 1024 * 1024)
        self.assertLess(len(package), mail.MAX_ATTACHMENT)
        self.assertEqual(mail.status(self.store, self.owner)['max_attachment_mb'], 25)
        with patch.object(mail, 'MAX_ATTACHMENT', len(package) - 1):
            with self.assertRaisesRegex(ValueError, '25MB'):
                mail._package(self.store, [doc_id], False)

    def test_gmail_oauth_state_pkce_and_verified_sender(self):
        env = {'CORAL_MAIL_KEY': Fernet.generate_key().decode(), 'CORAL_GMAIL_CLIENT_ID': 'client-id',
               'CORAL_GMAIL_CLIENT_SECRET': 'secret', 'CORAL_GMAIL_REDIRECT_URI': 'https://archive.example.com/api/mail/gmail/callback'}
        with patch.dict(os.environ, env):
            url = mail.gmail_start(self.store, self.owner)
            params = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            self.assertEqual(params['code_challenge_method'], ['S256'])
            self.assertIn('gmail.send', params['scope'][0])
            state = params['state'][0]
            with self.assertRaises(ValueError):
                mail.gmail_callback(self.store, self.owner, 'wrong-state', 'code')
            token = {'refresh_token': 'refresh', 'access_token': 'access', 'id_token': 'id-token'}
            verified = io.BytesIO(json.dumps({'aud': 'client-id', 'email_verified': 'true', 'email': 'owner@gmail.com'}).encode())
            with patch.object(mail, '_oauth_request', return_value=token), patch.object(mail.urllib.request, 'urlopen', return_value=verified):
                result = mail.gmail_callback(self.store, self.owner, state, 'code')
            self.assertEqual(result['address'], 'owner@gmail.com')
            with self.assertRaises(ValueError):
                mail.gmail_callback(self.store, self.owner, state, 'code')


if __name__ == '__main__':
    unittest.main()
