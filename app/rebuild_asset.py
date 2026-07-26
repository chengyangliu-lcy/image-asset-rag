from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.config import settings
from app.embedder import Embedder
from app.ingest import build_asset
from app.manifest import Manifest
from app.milvus_store import MilvusStore
from app.parsers import parse_asset_directory


def rebuild_asset(asset_type: str, source_id: str, page_no: int = 1) -> dict:
    settings.ensure_dirs()
    source_dir = settings.incoming_root / asset_type / source_id
    if not source_dir.exists():
        raise FileNotFoundError(f"Input asset directory not found: {source_dir}")

    parsed = parse_asset_directory(source_dir)
    asset = build_asset(parsed)
    if asset.asset_type != asset_type or asset.source_id != source_id or asset.page_no != page_no:
        raise ValueError(
            "Parsed asset identity mismatch: "
            f"expected {asset_type}/{source_id}/p{page_no:03d}, "
            f"got {asset.asset_type}/{asset.source_id}/p{asset.page_no:03d}"
        )

    embedding = Embedder().encode_document(asset.embedding_text)
    if embedding is None:
        raise ValueError("Embedding failed or returned empty vector")

    store = MilvusStore()
    store.create_collection()
    store.delete_asset_versions(asset.asset_type, asset.source_id, asset.page_no)
    store.insert_asset(asset, embedding)

    Manifest().append_success(asset, status="rebuilt")
    return {
        "status": "rebuilt",
        "asset_id": asset.asset_id,
        "asset_type": asset.asset_type,
        "source_id": asset.source_id,
        "page_no": asset.page_no,
        "image_url": asset.image_url,
        "sch_url": asset.sch_url,
        "metadata_path": asset.metadata_path,
        "embedding_dim": len(embedding),
        "embedding_backend": settings.embedding_backend,
        "embedding_model_path": settings.embedding_model_path,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild one image asset vector in Milvus")
    parser.add_argument("asset_type")
    parser.add_argument("source_id")
    parser.add_argument("--page-no", type=int, default=1)
    args = parser.parse_args()

    result = rebuild_asset(args.asset_type, args.source_id, page_no=args.page_no)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
