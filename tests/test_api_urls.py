from __future__ import annotations

import unittest

from app.api import rewrite_result_image_urls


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


if __name__ == "__main__":
    unittest.main()
