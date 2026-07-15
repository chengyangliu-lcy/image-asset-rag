import unittest

from scripts.evaluate_retrieval import key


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


if __name__ == "__main__":
    unittest.main()
