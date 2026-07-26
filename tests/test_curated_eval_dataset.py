import json
import unittest
from pathlib import Path

from scripts.build_curated_eval_dataset import (
    build_records,
    original_assets,
    validate_annotations,
)


class CuratedEvaluationDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.root = Path(__file__).resolve().parents[1]
        cls.annotations = json.loads(
            (cls.root / "data/evaluation/manual_fuzzy_annotations.json").read_text(
                encoding="utf-8"
            )
        )
        cls.assets = original_assets(cls.root / "data/incoming/schematic")

    def test_annotations_cover_every_original_asset(self) -> None:
        validate_annotations(self.annotations, self.assets)
        self.assertEqual(len(self.annotations["assets"]), 121)
        self.assertEqual(
            sum(len(item["queries"]) for item in self.annotations["assets"]),
            242,
        )
        self.assertEqual(len(self.annotations["no_answer"]), 61)

    def test_serialized_dataset_has_expected_modes_and_splits(self) -> None:
        records = build_records(
            self.annotations,
            self.assets,
            Path("data/incoming/schematic"),
        )
        self.assertEqual(len(records), 303)
        self.assertEqual(sum(row["answer_mode"] == "exact" for row in records), 224)
        self.assertEqual(sum(row["answer_mode"] == "set" for row in records), 18)
        self.assertEqual(sum(row["answer_mode"] == "none" for row in records), 61)
        self.assertEqual(sum(row["split"] == "calibration" for row in records), 60)
        self.assertEqual(sum(row["split"] == "test" for row in records), 243)

    def test_checked_in_jsonl_matches_curated_source(self) -> None:
        expected = build_records(
            self.annotations,
            self.assets,
            Path("data/incoming/schematic"),
        )
        actual = [
            json.loads(line)
            for line in (
                self.root / "data/evaluation/retrieval_queries_fuzzy.jsonl"
            ).read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(actual, expected)


if __name__ == "__main__":
    unittest.main()
