import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from backend.extract import Extracted, extract_file
from backend import classification
from backend.store import ArchiveStore, safe_public_url
from backend.restore import restore


class ArchiveStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ArchiveStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_ingest_search_edit_restore_and_backup(self):
        saved = self.store.add_text('브랜드 캠페인 사례', '이 브랜드는 고객 참여형 광고 캠페인을 운영했다. 디자인 사례를 모았다.')
        self.assertTrue(self.store.process_next())
        doc = self.store.get_document(saved['id'])
        self.assertEqual(doc['status'], 'ready')
        self.assertIn('마케팅', doc['tags'])
        hits = self.store.search('브랜드 사례')
        self.assertEqual(hits[0]['id'], saved['id'])
        self.assertTrue(hits[0]['locator'])
        changed = self.store.update_document(saved['id'], {'title': '새 캠페인', 'tags': ['마케팅', '참고']})
        self.assertEqual(changed['version'], 2)
        self.assertEqual(self.store.search('새 캠페인')[0]['id'], saved['id'])
        restored = self.store.restore_revision(saved['id'], changed['revisions'][0]['id'])
        self.assertEqual(restored['title'], '브랜드 캠페인 사례')
        graph = self.store.graph()
        self.assertIn('topic:기타:검토 필요', {node['id'] for node in graph['nodes']})
        backup = Path(self.temp.name) / 'backup.zip'
        self.store.backup_to(backup)
        with zipfile.ZipFile(backup) as archive:
            self.assertIn('archive.sqlite3', archive.namelist())
            self.assertTrue(any(name.startswith('blobs/') for name in archive.namelist()))
        restored_dir = Path(self.temp.name) / 'restored'
        restore(backup, restored_dir, stopped=True)
        self.assertEqual(ArchiveStore(restored_dir).search('브랜드')[0]['id'], saved['id'])

    def test_unsupported_file_keeps_original_and_deduplicates(self):
        saved = self.store.add_file('archive.unknown', b'not extractable')
        self.assertTrue(self.store.process_next())
        doc = self.store.get_document(saved['id'])
        self.assertEqual(doc['status'], 'unsupported')
        self.assertEqual(self.store.file_info(saved['id'])[0].read_bytes(), b'not extractable')
        self.assertEqual(self.store.add_file('archive.unknown', b'not extractable'), {'id': saved['id'], 'duplicate': True})
        self.assertTrue(self.store.delete_document(saved['id']))
        self.assertFalse(self.store.search('archive'))

    def test_hwpx_extracts_text(self):
        path = Path(self.temp.name) / 'sample.hwpx'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('Contents/section0.xml', '<hp:section xmlns:hp="x"><hp:p><hp:run><hp:t>한글 자료 검색</hp:t></hp:run></hp:p></hp:section>')
        result = extract_file(path, path.name)
        self.assertEqual(result.status, 'ready')
        self.assertIn('한글 자료 검색', result.text)

    def test_long_extracted_unit_keeps_all_content_in_chunks(self):
        item = Extracted()
        item.add('가' * 45000, '3쪽')
        self.assertEqual(len(item.units), 3)
        self.assertEqual(sum(len(unit['text']) for unit in item.units), 45000)
        self.assertIn('3쪽', item.units[2]['locator'])

    def test_graph_keeps_all_documents_above_previous_display_limit(self):
        for index in range(405):
            self.store.add_text(f'자료 {index}', f'내용 {index}')
        graph = self.store.graph()
        self.assertEqual(graph['total_documents'], 405)
        self.assertEqual(graph['shown_documents'], 405)
        self.assertEqual(sum(node['type'] == 'document' for node in graph['nodes']), 405)
        self.assertFalse(graph['truncated'])

    def test_private_url_blocked(self):
        with self.assertRaises(ValueError):
            safe_public_url('http://127.0.0.1/private')

    def test_primary_display_rename_preserves_categories_and_future_documents(self):
        first = self.store.add_text('첫 자료', '강의 수업 과제 시험 학습 자료입니다.')['id']
        self.store.process_next()
        self.store.update_document(first, {'category': '학업'})
        self.store.rename_primary_display('학업', '나의 공부')
        self.assertEqual(self.store.get_document(first)['category'], '학업')
        self.assertEqual(ArchiveStore(self.temp.name).graph()['primary_labels']['학업'], '나의 공부')
        text = '교수 강의 수업 과제 시험 강의자료입니다.'
        expected = classification.classify(text, [{'text': text, 'locator': '줄 1'}], self.store.list_categories())['primary_category']
        second = self.store.add_text('새 자료', text)['id']
        self.store.process_next()
        self.assertEqual(self.store.get_document(second)['category'], expected)
        with self.assertRaises(ValueError):
            self.store.rename_primary_display('작업', '나의 공부')

    def test_reef_display_rename_preserves_documents_and_scope(self):
        first = self.store.add_text('첫 강의', '네트워크 강의에 관한 첫 번째 자료입니다.')['id']
        self.store.process_next()
        self.store.update_document(first, {'category': '학업', 'secondary_category': '네트워크보안'})
        self.store.rename_reef_display('학업', '네트워크보안', '보안 수업')
        second = self.store.add_text('다음 강의', '네트워크 강의에 관한 두 번째 자료입니다.')['id']
        self.store.process_next()
        self.store.update_document(second, {'category': '학업', 'secondary_category': '네트워크보안'})
        reopened = ArchiveStore(self.temp.name)
        graph = reopened.graph()
        reef = next(node for node in graph['nodes'] if node['id'] == 'topic:학업:네트워크보안')
        self.assertEqual(reef['display_label'], '보안 수업')
        self.assertEqual(reef['count'], 2)
        self.assertEqual(reopened.get_document(first)['secondary_category'], '네트워크보안')
        self.assertEqual(reopened.get_document(second)['secondary_category'], '네트워크보안')
        with self.assertRaises(ValueError):
            self.store.rename_reef_display('학업', '없는 과목', '새 이름')


if __name__ == '__main__':
    unittest.main()
