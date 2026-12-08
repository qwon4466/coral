import io
import tempfile
import unittest

from docx import Document
from backend.ai import fallback_metadata, extractive_overview
from backend.insights import word_counts, _text_chunks
from backend.store import ArchiveStore


class InsightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = ArchiveStore(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_korean_morphology_and_english_case_counts(self):
        result = word_counts('브랜드가 브랜드를 브랜드에서 연구했다. AI ai Ai.')
        counts = result['all']
        self.assertEqual(counts['브랜드'], 3)
        self.assertEqual(counts['ai'], 3)
        self.assertEqual(result['engine'], 'kiwipiepy')

    def test_words_are_not_split_at_analyzer_chunk_boundary(self):
        content = '산호 ' * 16666 + '브랜드가 브랜드를'
        result = word_counts(content)
        self.assertEqual(result['all']['브랜드'], 2)
        self.assertEqual(''.join(_text_chunks(content)), content)

    def test_new_docx_counts_extracted_body_and_persists_after_restart(self):
        document = Document()
        document.add_paragraph('브랜드가 브랜드를 브랜드에서 연구했다. AI ai Ai.')
        document.add_paragraph('산호 산호')
        payload = io.BytesIO()
        document.save(payload)
        doc_id = self.store.add_file('제목에만있는단어.docx', payload.getvalue())['id']
        self.assertTrue(self.store.process_next())
        analysis = self.store.get_analysis(doc_id)
        self.assertEqual(analysis['status'], 'ready')
        self.assertEqual(analysis['words']['engine'], 'kiwipiepy')
        self.assertEqual(analysis['words']['count_version'], 2)
        self.assertEqual(analysis['words']['all']['브랜드'], 3)
        self.assertEqual(analysis['words']['all']['산호'], 2)
        self.assertEqual(analysis['words']['all']['ai'], 3)
        self.assertNotIn('제목에만있는단어', analysis['words']['all'])
        self.assertIn('브랜드가 브랜드를', self.store.get_document(doc_id)['content'])
        self.assertEqual(ArchiveStore(self.temp.name).get_analysis(doc_id)['words'], analysis['words'])

    def test_separate_words_do_not_form_compounds_or_inflate_total(self):
        result = word_counts('브랜드 사례 브랜드 사례 AI ai')
        self.assertEqual(result['all']['브랜드'], 2)
        self.assertEqual(result['all']['사례'], 2)
        self.assertNotIn('브랜드사례', result['all'])
        self.assertEqual(result['total_words'], 6)

    def test_local_summary_skips_table_of_contents_dot_leaders(self):
        metadata = fallback_metadata('프로젝트', '제1장 서론 ․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․․\n이 프로젝트는 로봇을 활용하여 이동 경로를 기록한다.')
        self.assertIn('로봇을 활용', metadata['summary'])
        self.assertNotIn('․․․․', metadata['summary'])

    def test_extractive_overview_covers_different_document_sections(self):
        body = '\n'.join(['첫 번째 문단은 프로젝트의 목적을 설명합니다.', '두 번째 문단은 설계 과정과 구성 요소를 설명합니다.', '세 번째 문단은 개발 과정과 구현 방법을 설명합니다.', '마지막 문단은 시험 결과와 향후 계획을 설명합니다.'])
        result = extractive_overview(body)
        self.assertIn('첫 번째', result)
        self.assertIn('마지막 문단', result)
        for excerpt in result.split('\n\n'):
            self.assertIn(excerpt, body)

    def test_ai_highlights_use_matching_source_excerpt_and_locator(self):
        details = self.store._make_details(
            {'source': 'openai', 'summary': '원문 기반 요약', 'tags': [], 'highlights': ['로봇이 실내 지도를 만든다']},
            [{'text': '로봇이 실내 지도를 만든다. 관제 화면에 표시한다.', 'locator': '3쪽'},
             {'text': '다른 참고 자료가 이어진다.', 'locator': '4쪽'}], '자료.pdf', '기술', [])
        self.assertEqual(details['highlights'][0]['locator'], '3쪽')
        self.assertIn('관제 화면', details['highlights'][0]['text'])

    def test_insights_relationship_growth_move_and_delete(self):
        first = self.store.add_text('브랜드 캠페인', '브랜드 캠페인 디자인 사례. 브랜드 고객 경험을 분석했다.')['id']
        second = self.store.add_text('광고 캠페인', '브랜드 캠페인 디자인 사례. 광고 고객 경험을 분석했다.')['id']
        self.assertTrue(self.store.process_next())
        self.assertTrue(self.store.process_next())
        analysis = self.store.get_analysis(first)
        self.assertEqual(analysis['status'], 'ready')
        self.assertEqual(analysis['words']['all']['브랜드'], 2)
        self.assertTrue(analysis['details']['highlights'][0]['locator'])
        self.assertIn(second, [item['id'] for item in analysis['related']])
        before = self.store.graph()
        self.assertEqual(before['total_documents'], 2)
        self.assertTrue(any(edge['type'] == 'relation' for edge in before['edges']))
        changed = self.store.update_document(second, {'category': '학업'})
        self.assertEqual(changed['category'], '학업')
        self.assertEqual(self.store.get_analysis(second)['status'], 'ready')
        self.assertTrue(self.store.reanalyze(second))
        self.assertTrue(self.store.process_next())
        self.assertEqual(self.store.get_document(second)['category'], '학업')
        moved = self.store.graph()
        self.assertIn('topic:학업', {node['id'] for node in moved['nodes']})
        self.assertTrue(self.store.delete_document(second))
        self.assertEqual(self.store.graph()['total_documents'], 1)
        self.assertFalse(self.store.get_analysis(first)['related'])
        self.assertEqual(ArchiveStore(self.temp.name).get_analysis(first)['status'], 'ready')

    def test_simple_merge_order_sources_download_and_save(self):
        first = self.store.add_text('첫 문서', '첫 번째 원문 내용이다.')['id']
        second = self.store.add_text('둘째 문서', '두 번째 원문 내용이다.')['id']
        self.store.process_next(); self.store.process_next()
        category = self.store.get_document(first)['category']
        job = self.store.create_merge(category, [second, first], 'simple', '합친 문서')
        self.assertEqual(job['status'], 'queued')
        self.assertTrue(self.store.process_merge_next())
        result = self.store.get_merge(job['id'])
        self.assertEqual(result['status'], 'ready')
        self.assertLess(result['result_text'].index('두 번째 원문'), result['result_text'].index('첫 번째 원문'))
        self.assertEqual(result['source_ids'], [second, first])
        saved = self.store.save_merge(job['id'])
        self.assertEqual(self.store.get_document(saved['id'])['source_ids'], [second, first])
        self.assertEqual(self.store.get_document(first)['content'], '첫 번째 원문 내용이다.')
        self.assertEqual(self.store.save_merge(job['id'])['id'], saved['id'])
        with self.assertRaises(ValueError):
            self.store.create_merge(category, [first, first], 'simple')

    def test_ai_merge_fails_explicitly_without_model(self):
        first = self.store.add_text('첫 문서', '첫 문서 원문 내용이다.')['id']
        second = self.store.add_text('둘째 문서', '둘째 문서 원문 내용이다.')['id']
        self.store.process_next(); self.store.process_next()
        category = self.store.get_document(first)['category']
        job = self.store.create_merge(category, [first, second], 'integrated')
        self.store.process_merge_next()
        result = self.store.get_merge(job['id'])
        self.assertEqual(result['status'], 'failed')
        self.assertIn('AI 모델', result['error'])

    def test_replaced_original_recomputes_counts_and_keeps_document_id(self):
        doc_id = self.store.add_text('초안', '브랜드 브랜드')['id']
        self.store.process_next()
        self.assertEqual(self.store.get_analysis(doc_id)['words']['all']['브랜드'], 2)
        replaced = self.store.replace_file(doc_id, '새 자료.txt', '산호 산호 산호'.encode())
        self.assertEqual(replaced['id'], doc_id)
        self.assertEqual(self.store.get_analysis(doc_id)['status'], 'queued')
        self.store.process_next()
        self.assertEqual(self.store.get_analysis(doc_id)['words']['all']['산호'], 3)
        self.assertNotIn('브랜드', self.store.get_analysis(doc_id)['words']['all'])
        self.assertEqual(self.store.get_document(doc_id)['original_name'], '새 자료.txt')

    def test_migration_does_not_reclassify_existing_manual_category(self):
        doc_id = self.store.add_text('브랜드 메모', '브랜드 사례')['id']
        self.store.process_next()
        self.store.update_document(doc_id, {'category': '기타'})
        self.assertEqual(ArchiveStore(self.temp.name).get_document(doc_id)['category'], '기타')


if __name__ == '__main__':
    unittest.main()
