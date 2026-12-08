import json
import io
import zipfile
import http.client
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest.mock import patch

from backend import server
from backend.store import ArchiveStore


class HttpTests(unittest.TestCase):
    def test_selected_documents_zip_contains_originals(self):
        ids = []
        for name, content in [('one.txt', b'first'), ('two.txt', b'second')]:
            status, body, _ = self.call('/api/files', 'POST', content, {'X-Filename': name})
            self.assertEqual(status, 201)
            ids.append(json.loads(body)['id'])
        status, body, headers = self.call('/api/documents/download-zip', 'POST', json.dumps({'document_ids': ids}).encode(), {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        self.assertEqual(headers['Content-Type'], 'application/zip')
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            self.assertEqual(archive.read(f'{ids[0]}_one.txt'), b'first')
            self.assertEqual(archive.read(f'{ids[1]}_two.txt'), b'second')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_store = server.store
        server.store = ArchiveStore(self.temp.name)
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base = f'http://127.0.0.1:{self.httpd.server_port}'

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        server.store = self.original_store
        self.temp.cleanup()

    def call(self, path, method='GET', body=None, headers=None):
        connection = http.client.HTTPConnection('127.0.0.1', self.httpd.server_port, timeout=5)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, response.read(), response.headers
        finally:
            connection.close()

    def test_file_to_search_to_original_http_flow(self):
        status, body, _ = self.call('/api/files', 'POST', '브랜드 광고 사례를 정리했다.'.encode(), {'X-Filename': 'campaign.txt'})
        self.assertEqual(status, 201)
        doc_id = json.loads(body)['id']
        self.assertTrue(server.store.process_next())
        status, body, _ = self.call('/api/search?q=%EB%B8%8C%EB%9E%9C%EB%93%9C')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['results'][0]['id'], doc_id)
        status, body, headers = self.call(f'/api/documents/{doc_id}/file')
        self.assertEqual(status, 200)
        self.assertEqual(body.decode(), '브랜드 광고 사례를 정리했다.')
        self.assertIn('filename*', headers['Content-Disposition'])
        status, body, _ = self.call('/api/ask', 'POST', json.dumps({'question': '브랜드 광고'}).encode(), {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['sources'])

    def test_mail_routes_fail_closed_without_owner_access(self):
        status, _, _ = self.call('/api/mail/status')
        self.assertEqual(status, 403)
        status, _, _ = self.call('/api/mail/send', 'POST', b'{}', {'Content-Type': 'application/json'})
        self.assertEqual(status, 403)

    def test_primary_display_name_is_returned_by_graph(self):
        payload = json.dumps({'primary_category': '학업', 'display_name': '공부 바다'}).encode()
        status, _, _ = self.call('/api/categories/display-name', 'POST', payload, {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        status, body, _ = self.call('/api/graph')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['primary_labels']['학업'], '공부 바다')

    def test_reef_display_name_api(self):
        doc = server.store.add_text('강의', '네트워크 강의에 대한 학습 자료입니다.')['id']
        server.store.process_next()
        server.store.update_document(doc, {'category': '학업', 'secondary_category': '네트워크보안'})
        body = json.dumps({'primary_category': '학업', 'secondary_category': '네트워크보안', 'display_name': '보안 과목'}).encode()
        status, _, _ = self.call('/api/reefs/display-name', 'POST', body, {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        _, body, _ = self.call('/api/graph')
        reef = next(node for node in json.loads(body)['nodes'] if node['id'] == 'topic:학업:네트워크보안')
        self.assertEqual(reef['display_label'], '보안 과목')

    def test_analysis_merge_preview_download_and_saved_document_http_flow(self):
        ids = []
        for title, content in [('첫', '브랜드 캠페인 첫 번째 원문이다.'), ('둘째', '브랜드 캠페인 두 번째 원문이다.')]:
            status, body, _ = self.call('/api/text', 'POST', json.dumps({'title': title, 'content': content}).encode(),
                                        {'Content-Type': 'application/json'})
            self.assertEqual(status, 201)
            ids.append(json.loads(body)['id'])
            server.store.process_next()
        status, body, _ = self.call(f'/api/documents/{ids[0]}/analysis')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['status'], 'ready')
        category = server.store.get_document(ids[0])['category']
        payload = json.dumps({'category': category, 'source_ids': ids, 'mode': 'simple', 'title': '병합 결과'}).encode()
        status, body, _ = self.call('/api/merges', 'POST', payload, {'Content-Type': 'application/json'})
        self.assertEqual(status, 202)
        merge_id = json.loads(body)['id']
        server.store.process_next()
        status, body, _ = self.call(f'/api/merges/{merge_id}')
        self.assertEqual(json.loads(body)['status'], 'ready')
        status, body, headers = self.call(f'/api/merges/{merge_id}/download')
        self.assertEqual(status, 200)
        self.assertIn('attachment', headers['Content-Disposition'])
        self.assertIn('첫 번째 원문', body.decode())
        status, body, _ = self.call(f'/api/merges/{merge_id}/save', 'POST')
        self.assertEqual(status, 201)
        self.assertEqual(server.store.get_document(json.loads(body)['id'])['source_ids'], ids)

    def test_classification_preview_apply_and_alias_http_flow(self):
        created = server.store.add_text('임의 파일명', '프로젝트명: CORAL\n서비스 기능명세서와 시스템 개발 계획서이다.')['id']
        server.store.process_next()
        payload = json.dumps({'primary_category': '작업', 'name': 'CORAL', 'alias': 'Coral Service'}).encode()
        status, body, _ = self.call('/api/categories/alias', 'POST', payload, {'Content-Type': 'application/json'})
        self.assertEqual(status, 201)
        status, body, _ = self.call('/api/categories')
        self.assertIn('Coral Service', json.loads(body)['categories'][0]['aliases'])
        with server.store.db() as con:
            con.execute("UPDATE documents SET category='학업',secondary_category='',classification_status='legacy' WHERE id=?", (created,))
        status, body, _ = self.call('/api/reclassifications/preview', 'POST', b'{"source_ids":null}', {'Content-Type': 'application/json'})
        self.assertEqual(status, 202)
        batch_id = json.loads(body)['id']
        server.store.process_classification_next()
        status, body, _ = self.call(f'/api/reclassifications/{batch_id}')
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['preview'][0]['proposed']['primary_category'], '작업')
        status, body, _ = self.call(f'/api/reclassifications/{batch_id}/apply', 'POST', b'{}', {'Content-Type': 'application/json'})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)['applied'], [created])

    def test_cloudflare_mode_blocks_every_route_without_valid_jwt(self):
        with patch.dict('os.environ', {'ARCHIVE_REQUIRE_CF_ACCESS': '1', 'ARCHIVE_PUBLIC_HOSTNAME': 'archive.example.com'}), patch.object(server.access, 'verify', side_effect=lambda token: token == 'valid'):
            for path, method in [('/', 'GET'), ('/api/health', 'GET'), ('/api/backup', 'GET'), ('/api/documents/1/file', 'GET'), ('/api/files', 'POST'), ('/api/documents/1', 'PATCH'), ('/api/documents/1', 'DELETE')]:
                status, _, _ = self.call(path, method)
                self.assertEqual(status, 403, (method, path))
            status, _, _ = self.call('/api/health', headers={'Cf-Access-Jwt-Assertion': 'valid'})
            self.assertEqual(status, 200)
            status, _, _ = self.call('/api/text', 'POST', b'{}', {'Cf-Access-Jwt-Assertion': 'valid', 'Origin': 'https://other.example'})
            self.assertEqual(status, 403)

    def test_private_worker_gateway_requires_its_secret(self):
        with patch.dict('os.environ', {'ARCHIVE_PROXY_SECRET': 'test-private-secret'}):
            for path, method in [('/', 'GET'), ('/api/backup', 'GET'), ('/api/files', 'POST')]:
                status, _, _ = self.call(path, method)
                self.assertEqual(status, 403, (method, path))
            status, _, _ = self.call('/api/health', headers={'X-Archive-Proxy-Secret': 'wrong'})
            self.assertEqual(status, 403)
            status, _, _ = self.call('/api/health', headers={'X-Archive-Proxy-Secret': 'test-private-secret'})
            self.assertEqual(status, 200)


if __name__ == '__main__':
    unittest.main()
