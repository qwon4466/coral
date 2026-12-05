import tempfile
import unittest

from backend.store import ArchiveStore


class EvolutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ArchiveStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_document_date_precedes_upload_order_and_manual_order_is_view_only(self):
        final = self.store.add_text('보고', '프로젝트명: CORAL\n작성일: 2026-05-10\n결과보고서: 검색 기능을 구현하고 테스트를 완료했다.')['id']
        plan = self.store.add_text('계획', '프로젝트명: CORAL\n작성일: 2026-01-10\n계획서: 문서 검색 기능을 구현할 예정이다.')['id']
        self.store.process_next(); self.store.process_next()
        self.store.update_document(final, {'category': '작업', 'secondary_category': 'CORAL', 'tertiary_category': '결과보고서'})
        self.store.update_document(plan, {'category': '작업', 'secondary_category': 'CORAL', 'tertiary_category': '계획서'})
        before = self.store.get_evolution('작업', 'CORAL')
        self.assertEqual([item['id'] for item in before['documents']], [plan, final])
        self.assertEqual(before['documents'][0]['internal_date'], '2026-01-10')
        self.assertEqual(before['documents'][1]['stage'], '결과')
        self.assertFalse(before['documents'][1]['explicit_removals'])
        comparison = self.store.compare_evolution('작업', 'CORAL', plan, final)
        self.assertEqual(comparison['second']['id'], final)
        changed = self.store.reorder_evolution('작업', 'CORAL', [final, plan])
        self.assertEqual([item['id'] for item in changed['documents']], [final, plan])
        self.assertEqual(self.store.get_document(final)['content'], '프로젝트명: CORAL\n작성일: 2026-05-10\n결과보고서: 검색 기능을 구현하고 테스트를 완료했다.')

    def test_different_project_cannot_be_compared(self):
        first = self.store.add_text('A', '프로젝트명: A\n계획서 내용을 정리한다.')['id']
        second = self.store.add_text('B', '프로젝트명: B\n계획서 내용을 정리한다.')['id']
        self.store.process_next(); self.store.process_next()
        self.store.update_document(first, {'category': '작업', 'secondary_category': 'A'})
        self.store.update_document(second, {'category': '작업', 'secondary_category': 'B'})
        with self.assertRaises(ValueError):
            self.store.compare_evolution('작업', 'A', first, second)


if __name__ == '__main__':
    unittest.main()
