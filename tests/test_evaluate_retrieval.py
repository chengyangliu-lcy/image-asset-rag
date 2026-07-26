import unittest

from scripts.evaluate_retrieval import (
    apply_threshold,
    calibrate_threshold,
    key,
    normalize_record,
    query_metrics,
    summarize,
)


class RetrievalEvaluationTest(unittest.TestCase):
    def test_key_uses_asset_identity_and_defaults_page(self) -> None:
        self.assertEqual(
            key({"asset_type": "schematic", "source_id": "A", "page_no": 1}),
            ("schematic", "A", 1),
        )
        self.assertEqual(
            key({"asset_type": "schematic", "source_id": "A"}),
            ("schematic", "A", 1),
        )

    def test_legacy_record_is_normalized(self) -> None:
        record = normalize_record(
            {
                "query": "legacy",
                "answer": {
                    "asset_type": "schematic",
                    "source_id": "A",
                    "page_no": 1,
                },
            },
            1,
        )
        self.assertEqual(record["answer_mode"], "exact")
        self.assertEqual(record["relevant_assets"][0]["grade"], 3)
        self.assertEqual(record["dataset"], "detailed_legacy")

    def test_query_metrics_supports_multiple_relevant_assets(self) -> None:
        record = normalize_record(
            {
                "query_id": "set",
                "query": "query",
                "answer_mode": "set",
                "relevant_assets": [
                    {"asset_type": "schematic", "source_id": "A", "page_no": 1, "grade": 3},
                    {"asset_type": "schematic", "source_id": "B", "page_no": 1, "grade": 2},
                ],
            },
            1,
        )
        results = [
            {"asset_type": "schematic", "source_id": "X", "page_no": 1},
            {"asset_type": "schematic", "source_id": "B", "page_no": 1},
        ]
        metrics = query_metrics(record, results)
        self.assertFalse(metrics["success_at_1"])
        self.assertTrue(metrics["success_at_3"])
        self.assertEqual(metrics["first_relevant_rank"], 2)
        self.assertAlmostEqual(metrics["recall_at_5"], 0.5)
        self.assertGreater(metrics["ndcg_at_5"], 0.0)
        self.assertLess(metrics["ndcg_at_5"], 1.0)

    def test_no_answer_metrics_tracks_returned_results(self) -> None:
        record = normalize_record(
            {
                "query_id": "none",
                "query": "query",
                "answer_mode": "none",
                "relevant_assets": [],
            },
            1,
        )
        self.assertFalse(query_metrics(record, [])["returned_any"])
        self.assertTrue(
            query_metrics(
                record,
                [{"asset_type": "schematic", "source_id": "X", "page_no": 1}],
            )["returned_any"]
        )

    def test_threshold_rejects_or_keeps_the_whole_ranked_list(self) -> None:
        results = [{"score": 0.8}, {"score": 0.2}]

        self.assertEqual(apply_threshold(results, 0.5), results)
        self.assertEqual(apply_threshold(results, 0.9), [])
        self.assertEqual(apply_threshold(results, 0.9, query_confidence=0.95), results)

    def test_threshold_calibration_separates_positive_and_negative(self) -> None:
        def detail(query_id: str, mode: str, score: float) -> dict:
            return {
                "record": {
                    "query_id": query_id,
                    "answer_mode": mode,
                    "split": "calibration",
                },
                "raw_results": [{"score": score}],
            }

        calibration = calibrate_threshold(
            [
                detail("p1", "exact", 0.9),
                detail("p2", "exact", 0.8),
                detail("n1", "none", 0.4),
                detail("n2", "none", 0.3),
            ]
        )
        self.assertTrue(calibration["recall_constraint_satisfied"])
        self.assertAlmostEqual(calibration["selected_metrics"]["macro_f1"], 1.0)
        self.assertGreater(calibration["selected_threshold"], 0.4)
        self.assertLessEqual(calibration["selected_threshold"], 0.8)

    def test_summary_reports_success_and_rejection(self) -> None:
        positive_record = normalize_record(
            {
                "query_id": "p",
                "query": "positive",
                "answer_mode": "exact",
                "relevant_assets": [
                    {"asset_type": "schematic", "source_id": "A", "page_no": 1}
                ],
            },
            1,
        )
        none_record = normalize_record(
            {
                "query_id": "n",
                "query": "negative",
                "answer_mode": "none",
                "relevant_assets": [],
            },
            2,
        )
        positive_results = [
            {"asset_type": "schematic", "source_id": "A", "page_no": 1}
        ]
        details = [
            {
                "record": positive_record,
                "results": positive_results,
                "metrics": query_metrics(positive_record, positive_results),
            },
            {
                "record": none_record,
                "results": [],
                "metrics": query_metrics(none_record, []),
            },
        ]
        summary = summarize(details, threshold=0.5)
        self.assertEqual(summary["success_at_1"], 1.0)
        self.assertEqual(summary["correct_reject_rate"], 1.0)
        self.assertEqual(summary["false_accept_rate"], 0.0)


if __name__ == "__main__":
    unittest.main()
