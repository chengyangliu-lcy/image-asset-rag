from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from app.config import settings
from app.embedder import Embedder
from app.manifest import Manifest
from app.milvus_store import MilvusStore
from app.models import ImageAsset, ParsedAsset
from app.parsers import parse_asset_directory
from app.utils import json_dumps, safe_id, sha256_file, sha256_text, utc_now


def build_asset(parsed: ParsedAsset) -> ImageAsset:
    settings.ensure_dirs()
    asset_type = safe_id(parsed.asset_type)
    source_id = safe_id(parsed.source_id)
    ext = parsed.image_file.suffix.lower()
    filename = f"p{parsed.page_no:03d}{ext}"

    asset_dir = settings.asset_root / asset_type / source_id
    metadata_dir = settings.metadata_root / asset_type / source_id
    asset_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)

    target_image = asset_dir / filename
    shutil.copy2(parsed.image_file, target_image)

    target_sch: Path | None = None
    sch_hash = ""
    source_filename = ""
    if parsed.source_file and parsed.source_file.exists():
        source_filename = parsed.source_file.name
        target_sch = asset_dir / source_filename
        shutil.copy2(parsed.source_file, target_sch)
        sch_hash = sha256_file(parsed.source_file)

    target_metadata = metadata_dir / "asset.json"
    target_metadata.write_text(
        json.dumps(parsed.metadata_json, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    metadata_hash = sha256_text(json_dumps(parsed.metadata_json))

    image_hash = sha256_file(parsed.image_file)
    content_hash = sha256_text(parsed.embedding_text + image_hash + metadata_hash + sch_hash)
    asset_id = f"{asset_type}:{source_id}:p{parsed.page_no:03d}:{content_hash[:8]}"
    now = utc_now()
    sch_url = (
        settings.download_url(asset_type, source_id, source_filename)
        if source_filename else ""
    )
    image_url = settings.image_url(asset_type, source_id, filename)
    retrieval_context = parsed.retrieval_context
    retrieval_context = f"{retrieval_context}\n图片预览链接：{image_url}"
    if sch_url:
        retrieval_context = f"{retrieval_context}\n原理图下载链接：{sch_url}"

    return ImageAsset(
        asset_id=asset_id,
        asset_type=asset_type,
        source_id=source_id,
        page_no=parsed.page_no,
        title=parsed.title,
        summary=parsed.summary,
        category=parsed.category,
        keywords=parsed.keywords,
        tags=parsed.tags,
        embedding_text=parsed.embedding_text,
        image_path=str(target_image),
        image_url=image_url,
        metadata_path=str(target_metadata),
        source_path=str(parsed.source_path),
        content_hash=content_hash,
        image_hash=image_hash,
        metadata_hash=metadata_hash,
        is_latest=True,
        created_at=now,
        updated_at=now,
        sch_path=str(target_sch) if target_sch else "",
        sch_url=sch_url,
        sch_hash=sch_hash,
        source_filename=source_filename,
        topology_status=str(
            (parsed.metadata_json.get("derived_facts") or {}).get("topology_status", "unknown")
        ),
        component_count=len((parsed.metadata_json.get("raw_facts") or {}).get("components_list") or []),
        net_count=len(
            set((parsed.metadata_json.get("derived_facts") or {})
                .get("connectivity", {}).get("nets") or [])
        ),
        connection_count=len(
            (parsed.metadata_json.get("derived_facts") or {})
            .get("connectivity", {}).get("connections") or []
        ),
        retrieval_context=retrieval_context,
        metadata_json=parsed.metadata_json,
    )


def iter_asset_dirs(input_dir: Path) -> list[Path]:
    if not input_dir.exists():
        raise FileNotFoundError(input_dir)
    if any(p.is_file() for p in input_dir.iterdir()):
        return [input_dir]
    leaf_dirs: list[Path] = []
    for path in sorted(input_dir.rglob("*")):
        if not path.is_dir():
            continue
        relative_parts = path.relative_to(input_dir).parts
        if any(part.startswith("_") for part in relative_parts):
            continue
        if any(child.is_file() for child in path.iterdir()):
            leaf_dirs.append(path)
    return leaf_dirs


def ingest_directory(
    input_dir: Path,
    dry_run: bool = False,
    fresh_collection: bool = False,
) -> dict:
    settings.ensure_dirs()
    manifest = Manifest()
    embedder = Embedder()
    store = MilvusStore()
    store.create_collection()

    stats = {"scanned": 0, "inserted": 0, "skipped": 0, "failed": 0, "errors": []}
    for directory in iter_asset_dirs(input_dir):
        stats["scanned"] += 1
        try:
            parsed = parse_asset_directory(directory)
            asset = build_asset(parsed)
            if not fresh_collection and manifest.has_same_content(
                asset.asset_type, asset.source_id, asset.page_no, asset.content_hash
            ):
                manifest.append_skip(asset)
                stats["skipped"] += 1
                continue
            if not dry_run and not fresh_collection and store.asset_exists(asset.asset_id):
                manifest.append_success(asset, status="reconciled_existing_milvus")
                stats["skipped"] += 1
                continue
            embedding = embedder.encode_document(asset.embedding_text)
            if embedding is None:
                raise ValueError("Embedding failed or returned empty vector")
            if not dry_run:
                store.insert_asset(asset, embedding, delete_previous=not fresh_collection)
                manifest.append_success(asset)
            stats["inserted"] += 1
        except Exception as exc:
            stats["failed"] += 1
            error = f"{type(exc).__name__}: {exc}"
            stats["errors"].append({"path": str(directory), "error": error})
            manifest.append_failure(str(directory), error)
    return stats


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest image assets into Milvus")
    parser.add_argument("--input-dir", type=Path, default=settings.incoming_root)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--drop-collection", action="store_true")
    args = parser.parse_args()

    if args.drop_collection:
        store = MilvusStore()
        store.create_collection(drop_if_exists=True)

    result = ingest_directory(
        args.input_dir,
        dry_run=args.dry_run,
        fresh_collection=args.drop_collection,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
