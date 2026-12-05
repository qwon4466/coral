import tempfile
import unittest

from backend import reef_compare
from backend.store import ArchiveStore


class ReefCompareTests(unittest.TestCase):
    def setUp(self):
        self.mine_dir = tempfile.TemporaryDirectory()
        self.peer_dir = tempfile.TemporaryDirectory()
        self.mine = ArchiveStore(self.mine_dir.name)
        self.peer = ArchiveStore(self.peer_dir.name)

    def tearDown(self):
        self.mine_dir.cleanup(); self.peer_dir.cleanup()

    @staticmethod
    def add(store, title, content):
        doc_id = store.add_text(title, content)['id']
        store.process_next()
        store.update_document(doc_id, {'category': '학업', 'secondary_category': '네트워크 보안'})
        return doc_id

    def test_consent_manifest_compares_content_not_filename(self):
        shared = '네트워크 보안 강의에서는 접근 제어 규칙을 설정하고 매일 백업을 검증한다.'
        a = self.add(self.mine, '첫 이름', shared)
        b = self.add(self.mine, '같은 이름', '스위치 포트 설정 실습에서는 VLAN을 나누고 통신을 시험한다.')
        self.add(self.peer, '전혀 다른 이름', shared)
        self.add(self.peer, '같은 이름', '무선 AP 신호를 측정하고 실험 결과를 기록한다.')
        manifest = self.peer.compare_manifest('학업', '네트워크 보안')
        self.assertNotIn('original_path', str(manifest))
        self.assertNotIn(shared, str(manifest))
        result = self.mine.compare_reef('owner@example.com', '학업', '네트워크 보안', manifest)
        self.assertEqual(len(result['common']), 1)
        self.assertEqual(result['common'][0]['mine'], str(a))
        self.assertEqual([item['id'] for item in result['mine_only']], [str(b)])
        self.assertEqual(len(result['peer_only']), 1)
        self.assertTrue(result['peer_unverified'])
        self.assertEqual(len(self.mine.compare_history('owner@example.com')), 1)

    def test_bad_manifest_rejected_and_owner_access_disabled_by_default(self):
        self.add(self.mine, '메모', '네트워크 장비를 점검하고 백업을 확인한다.')
        with self.assertRaises(ValueError):
            self.mine.compare_reef('owner@example.com', '학업', '네트워크 보안', {'format': 'other', 'documents': []})
        with self.assertRaises(PermissionError):
            reef_compare.owner_email()

    def test_shared_passage_alone_is_not_an_identical_document(self):
        left = {'file_hash': 'a' * 64, 'text_hash': 'b' * 64, 'passage_hashes': ['c' * 64], 'keywords': []}
        right = {'file_hash': 'd' * 64, 'text_hash': 'e' * 64, 'passage_hashes': ['c' * 64], 'keywords': []}
        score, reason, exact = reef_compare._score(left, right)
        self.assertEqual(score, 1.0)
        self.assertFalse(exact)
        self.assertIn('확인 필요', reason)


if __name__ == '__main__':
    unittest.main()
