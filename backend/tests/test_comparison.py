import unittest

from backend.comparison import compare_passages, fingerprint, passages


class ComparisonTests(unittest.TestCase):
    def test_fingerprint_ignores_spacing_and_case(self):
        self.assertEqual(fingerprint("  Hello   바다  "), fingerprint("hello 바다"))

    def test_passage_results_have_exclusive_counts_and_evidence(self):
        original = "네트워크 장비는 매일 자동으로 백업하고 검증한다."
        source = [{"id": 7, "units": [{"text": original, "locator": "2쪽"}]}]
        current = passages([
            {"text": original, "locator": "1쪽"},
            {"text": "수중 센서는 조류의 이동을 기록하여 실험 데이터로 저장한다.", "locator": "3쪽"},
        ])
        result = compare_passages(current, source)
        self.assertEqual(result["counts"]["duplicate"], 1)
        self.assertEqual(result["counts"]["new"], 1)
        self.assertEqual(sum(result["counts"].values()), result["total_units"])
        self.assertEqual(result["items"][0]["source_locator"], "2쪽")
        self.assertAlmostEqual(sum(result["rates"].values()), 1)

    def test_no_comparison_is_baseline_without_invented_novelty_score(self):
        result = compare_passages(passages([{"text": "실험 결과를 매주 기록하고 검토할 예정이다.", "locator": "1쪽"}]), [])
        self.assertEqual(result["status"], "baseline")
        self.assertIsNone(result["rates"]["new"])


if __name__ == "__main__":
    unittest.main()
