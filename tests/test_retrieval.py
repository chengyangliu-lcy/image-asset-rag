from __future__ import annotations

import unittest
from pathlib import Path

from app.retrieval import (
    AssetRetrievalProfile,
    BM25Index,
    adaptive_dense_weight,
    assess_constraints,
    normalize_text,
    parse_query_intent,
)
from scripts.build_retrieval_profiles import build_profiles, core_models


class RetrievalNormalizationTest(unittest.TestCase):
    def test_normalizes_arbitrary_chinese_numbers_and_units(self) -> None:
        intent = parse_query_intent("四十八伏转十二伏，二点五安，封装SOP-16")

        self.assertIn("48v", intent.quantities)
        self.assertIn("12v", intent.quantities)
        self.assertIn("2.5a", intent.quantities)
        self.assertIn("sop16", intent.packages)

    def test_normalizes_package_alias_without_asset_specific_rules(self) -> None:
        intent = parse_query_intent("输入九伏，想用DPAK封装")

        self.assertEqual(normalize_text("DPAK"), "to252")
        self.assertIn("to252", intent.packages)
        self.assertNotIn("to-252", intent.model_numbers)

    def test_extracts_negation_as_free_text_not_feature_enum(self) -> None:
        intent = parse_query_intent("这个方案不要外接上拉电阻")

        self.assertEqual(intent.forbidden_phrases, ("外接上拉电阻",))

    def test_adaptive_weight_uses_query_information_amount(self) -> None:
        short = parse_query_intent("找个新器件接口")
        long = parse_query_intent(" ".join(f"字段{index}" for index in range(80)))

        self.assertGreater(adaptive_dense_weight(short), adaptive_dense_weight(long))
        self.assertGreaterEqual(adaptive_dense_weight(long), 0.0)
        self.assertLessEqual(adaptive_dense_weight(short), 1.0)


class RetrievalProfileTest(unittest.TestCase):
    def test_builder_covers_all_source_assets_without_source_id_overrides(self) -> None:
        profiles = build_profiles(Path("data/incoming/schematic"))

        self.assertEqual(len(profiles), 121)
        self.assertEqual(len({profile["source_id"] for profile in profiles}), 121)
        self.assertTrue(all(len(profile["semantic_text"]) <= 800 for profile in profiles))
        self.assertTrue(all("TEST-PAD" not in profile["semantic_text"] for profile in profiles))

    def test_model_conflict_uses_generic_field_precedence(self) -> None:
        models, conflicts = core_models(
            {
                "function_summary": "控制模块",
                "category": "ABC123 控制器",
                "retrieval_keywords": [],
            },
            [{"designator": "U1", "comment": "XYZ987Q"}],
        )

        self.assertEqual(models, ["xyz987q"])
        self.assertEqual(len(conflicts), 1)

    def test_bm25_supports_unseen_profile_terms(self) -> None:
        profile = AssetRetrievalProfile(
            asset_type="schematic",
            source_id="NEW-ASSET",
            page_no=1,
            function_family="新器件接口",
            short_description="使用ZXCV9876实现四十八伏接口",
            model_numbers=("zxcv9876",),
            constraints={"quantities": ("48v",)},
            semantic_text="使用ZXCV9876实现四十八伏接口",
            lexical_text="ZXCV9876 四十八伏 接口",
        )
        results = BM25Index([profile]).search("找ZXCV9876接口", 5)

        self.assertEqual(results[0][0].source_id, "NEW-ASSET")

    def test_constraint_assessment_is_schema_driven(self) -> None:
        profile = AssetRetrievalProfile(
            asset_type="schematic",
            source_id="A",
            page_no=1,
            function_family="converter",
            short_description="",
            model_numbers=("xyz987",),
            constraints={"packages": ("sop16",), "quantities": ("48v", "12v")},
            semantic_text="converter",
            lexical_text="xyz987 sop16 48v 12v",
        )
        intent = parse_query_intent("XYZ987，四十八伏转十二伏，SOP16")
        assessment = assess_constraints(intent, profile)

        self.assertIn("model", assessment.matches)
        self.assertIn("package", assessment.matches)
        self.assertIn("quantity", assessment.matches)


if __name__ == "__main__":
    unittest.main()
