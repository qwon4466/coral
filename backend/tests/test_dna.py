import tempfile
import unittest

from backend.store import ArchiveStore


class DnaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ArchiveStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_first_document_is_baseline_second_compares_real_passage_and_snapshot_stays(self):
        text = '프로젝트명: CORAL\n네트워크 장비는 매일 자동으로 백업하고 검증한다.'
        first = self.store.add_text('첫 기록', text)['id']
        second = self.store.add_text('두 번째 기록', text)['id']
        self.store.process_next(); self.store.process_next()
        self.store.process_next(); self.store.process_next()
        baseline = self.store.get_dna(first)
        repeated = self.store.get_dna(second)
        self.assertEqual(baseline['result']['status'], 'baseline')
        self.assertIsNone(baseline['result']['rates']['new'])
        self.assertEqual(repeated['result']['counts']['duplicate'], 1)
        self.assertEqual(repeated['result']['items'][0]['source_id'], first)
        self.store.replace_file(second, 'changed.txt', '프로젝트명: CORAL\n수중 센서는 조류의 이동을 기록하고 실험 데이터로 저장한다.'.encode())
        self.store.process_next(); self.store.process_next()
        changed = self.store.get_dna(second)
        self.assertEqual(len(changed['history']), 2)
        self.assertNotEqual(changed['history'][0]['id'], repeated['history'][0]['id'])


if __name__ == '__main__':
    unittest.main()
