from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ImageAsset:
    asset_id: str
    asset_type: str
    source_id: str
    page_no: int
    title: str
    summary: str
    category: str
    keywords: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    embedding_text: str = ""
    image_path: str = ""
    image_url: str = ""
    metadata_path: str = ""
    source_path: str = ""
    content_hash: str = ""
    image_hash: str = ""
    metadata_hash: str = ""
    is_latest: bool = True
    created_at: str = ""
    updated_at: str = ""
    sch_path: str = ""
    sch_url: str = ""
    sch_hash: str = ""
    source_filename: str = ""
    topology_status: str = "unknown"
    component_count: int = 0
    net_count: int = 0
    connection_count: int = 0
    retrieval_context: str = ""
    metadata_json: dict[str, Any] = field(default_factory=dict)

    def to_manifest(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("metadata_json", None)
        return data


@dataclass
class ParsedAsset:
    asset_type: str
    source_id: str
    page_no: int
    title: str
    summary: str
    category: str
    keywords: list[str]
    tags: list[str]
    embedding_text: str
    image_file: Path
    metadata_file: Path | None
    source_path: Path
    metadata_json: dict[str, Any] = field(default_factory=dict)
    source_file: Path | None = None
    retrieval_context: str = ""
