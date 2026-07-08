from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import settings
from app.models import ImageAsset
from app.utils import utc_now


class Manifest:
    def __init__(self, path: Path | None = None, failed_path: Path | None = None) -> None:
        self.path = path or settings.manifest_path
        self.failed_path = failed_path or settings.failed_manifest_path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.failed_path.parent.mkdir(parents=True, exist_ok=True)
        self.records = self._load()

    def _load(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        records = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return records

    def has_same_content(self, asset_type: str, source_id: str, page_no: int, content_hash: str) -> bool:
        successful_statuses = {"inserted", "reconciled_existing_milvus"}
        return any(
            r.get("asset_type") == asset_type
            and r.get("source_id") == source_id
            and int(r.get("page_no") or 0) == page_no
            and r.get("content_hash") == content_hash
            and r.get("status") in successful_statuses
            for r in self.records
        )

    def append_success(self, asset: ImageAsset, status: str = "inserted") -> None:
        record = asset.to_manifest()
        record["status"] = status
        record["manifest_time"] = utc_now()
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.records.append(record)

    def append_skip(self, asset: ImageAsset) -> None:
        record = asset.to_manifest()
        record["status"] = "skipped_same_content"
        record["manifest_time"] = utc_now()
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.records.append(record)

    def append_failure(self, source_path: str, error: str) -> None:
        record = {"source_path": source_path, "error": error, "status": "failed", "time": utc_now()}
        with self.failed_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
