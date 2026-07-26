from __future__ import annotations

import unittest
from pathlib import Path

from app.ingest import build_asset
from app.parsers import parse_asset_directory
from app.retrieval import load_profile_map


class SchematicParserTest(unittest.TestCase):
    def test_extracts_source_sch_and_deterministic_summaries(self) -> None:
        parsed = parse_asset_directory(
            Path("data/incoming/schematic/CHM-00-30-001")
        )
        derived = parsed.metadata_json["derived_facts"]

        self.assertEqual(parsed.source_file.suffix.lower(), ".sch")
        self.assertEqual(len(derived["component_placements"]), 10)
        self.assertIn("共 10 个元件", derived["placement_summary"])
        self.assertIn("未提取脚级连接", derived["connectivity_summary"])
        self.assertEqual(derived["topology_status"], "partial")
        self.assertIn("器件调用", derived["script_summary"])
        self.assertIn("模块编号：CHM-00-30-001", parsed.embedding_text)
        self.assertIn("关键网络", parsed.embedding_text)
        self.assertIn("拓扑：partial", parsed.embedding_text)
        self.assertIn("拓扑：partial；元件 10 个", parsed.retrieval_context)
        self.assertNotIn("脚本语言", parsed.retrieval_context)

    def test_dense_embedding_text_is_independent_from_retrieval_profile(self) -> None:
        parsed = parse_asset_directory(
            Path("data/incoming/schematic/CHM-00-30-001")
        )
        profile = load_profile_map()[("schematic", "CHM-00-30-001", 1)]

        self.assertNotEqual(parsed.embedding_text, profile.semantic_text)
        self.assertNotIn("retrieval_profile", parsed.metadata_json)

    def test_archived_retrieval_context_contains_download_url(self) -> None:
        asset = build_asset(
            parse_asset_directory(Path("data/incoming/schematic/CHM-00-30-001"))
        )
        self.assertIn(asset.sch_url, asset.retrieval_context)
        self.assertIn(asset.image_url, asset.retrieval_context)
        self.assertTrue(asset.sch_path.endswith(".SCH"))


if __name__ == "__main__":
    unittest.main()
