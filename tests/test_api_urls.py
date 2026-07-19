from __future__ import annotations

import unittest

from app.api import rewrite_result_image_urls, rewrite_result_sch_urls


class ImageUrlRewriteTest(unittest.TestCase):
    def test_rewrites_localhost_url_to_request_host(self) -> None:
        results = [
            {
                "asset_type": "schematic",
                "source_id": "CHM-10-30-001",
                "image_url": "http://localhost:8020/assets/schematic/CHM-10-30-001/p001.png",
            }
        ]

        rewrite_result_image_urls(results, "http://192.168.1.10:8020")

        self.assertEqual(
            results[0]["image_url"],
            "http://192.168.1.10:8020/assets/schematic/CHM-10-30-001/p001.png",
        )

    def test_rewrites_sch_url_with_encoded_original_filename(self) -> None:
        results = [{
            "asset_type": "schematic",
            "source_id": "CHM-10-30-001",
            "source_filename": "名称：CHM-10-30-001.SCH",
            "sch_url": "http://localhost:8020/downloads/schematic/CHM-10-30-001/source.SCH",
        }]

        rewrite_result_sch_urls(results, "http://192.168.1.10:8020")

        self.assertEqual(
            results[0]["sch_url"],
            "http://192.168.1.10:8020/downloads/schematic/CHM-10-30-001/"
            "%E5%90%8D%E7%A7%B0%EF%BC%9ACHM-10-30-001.SCH",
        )


if __name__ == "__main__":
    unittest.main()
