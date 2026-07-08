from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.models import ParsedAsset
from app.parsers.base import AssetParser
from app.utils import compact_join, find_image_file, safe_id


class GenericImageParser(AssetParser):
    asset_type = "generic_image"

    def can_parse(self, directory: Path) -> bool:
        return find_image_file(directory) is not None

    def parse(self, directory: Path) -> ParsedAsset:
        asset_json = directory / "asset.json"
        data: dict[str, Any] = {}
        metadata_file: Path | None = None
        if asset_json.exists():
            data = json.loads(asset_json.read_text(encoding="utf-8"))
            metadata_file = asset_json

        image = find_image_file(directory, data.get("image_file"))
        if image is None:
            raise ValueError(f"No image file found in {directory}")

        description_file = self._find_description(directory, image)
        description = ""
        if description_file:
            description = description_file.read_text(encoding="utf-8", errors="ignore").strip()
            metadata_file = metadata_file or description_file

        asset_type = safe_id(data.get("asset_type") or self.asset_type)
        source_id = safe_id(data.get("source_id") or image.stem or directory.name)
        title = str(data.get("title") or image.stem or source_id)
        summary = str(data.get("summary") or description or title)
        category = str(data.get("category") or asset_type)
        keywords = [str(v) for v in data.get("keywords", []) if str(v).strip()]
        tags = [str(v) for v in data.get("tags", []) if str(v).strip()]
        page_no = int(data.get("page_no") or 1)

        embedding_text = compact_join(
            [
                f"图片类型：{asset_type}",
                f"编号：{source_id}",
                f"标题：{title}",
                f"分类：{category}",
                f"摘要：{summary}",
                "关键词：" + "；".join(keywords),
                "标签：" + "；".join(tags),
                description,
            ]
        )

        return ParsedAsset(
            asset_type=asset_type,
            source_id=source_id,
            page_no=page_no,
            title=title,
            summary=summary,
            category=category,
            keywords=keywords,
            tags=tags,
            embedding_text=embedding_text,
            image_file=image,
            metadata_file=metadata_file,
            source_path=directory,
            metadata_json=data,
        )

    def _find_description(self, directory: Path, image: Path) -> Path | None:
        candidates = [
            directory / "description.md",
            directory / "description.txt",
            directory / f"{image.stem}.md",
            directory / f"{image.stem}.txt",
        ]
        for path in candidates:
            if path.exists():
                return path
        return None

