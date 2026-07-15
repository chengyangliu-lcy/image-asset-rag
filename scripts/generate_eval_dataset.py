#!/usr/bin/env python3
"""Generate an editable retrieval evaluation dataset from successful ingest records."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


SUCCESS_STATUSES = {"inserted", "rebuilt", "reconciled_existing_milvus"}


def load_latest_records(path: Path) -> list[dict]:
    latest: dict[tuple[str, str, int], dict] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("status") not in SUCCESS_STATUSES:
            continue
        key = (str(row.get("asset_type")), str(row.get("source_id")), int(row.get("page_no") or 0))
        latest[key] = row
    return list(latest.values())


def clean(text: str, source_id: str) -> str:
    value = str(text or "").replace(source_id, "")
    value = re.sub(r"/\s*(?:CHM-[0-9-]+)?\.SCH\b", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s*\.SCH\b", "", value, flags=re.IGNORECASE)
    value = re.sub(r"\s+", " ", value).strip(" /；，。")
    return value


def make_query(row: dict) -> str:
    source_id = str(row.get("source_id", ""))
    title = clean(row.get("title", ""), source_id)
    category = clean(row.get("category", ""), source_id)
    summary = clean(row.get("summary", ""), source_id)
    keywords = [clean(x, source_id) for x in (row.get("keywords") or [])]
    keywords = [x for x in keywords if x and not re.fullmatch(r"\d+", x)]

    details = summary[:220] if summary else "；".join(keywords[:8])
    for repeated in (title, category):
        if repeated:
            details = details.replace(repeated, "")
    details = re.sub(r"[。；，、 ]{2,}", "，", details).strip("，；。 ")
    if category and category != title:
        return f"我想找一份{category}的电路参考，功能上需要覆盖{title}，并且具备这些特征：{details}"
    return f"我需要查找{title}相关的电路方案，已知它包含这些功能或器件特征：{details}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate retrieval queries with expected answers")
    parser.add_argument("--manifest", type=Path, default=Path("data/manifests/ingest_manifest.jsonl"))
    parser.add_argument("--output", type=Path, default=Path("data/evaluation/retrieval_queries.jsonl"))
    args = parser.parse_args()

    rows = sorted(load_latest_records(args.manifest), key=lambda r: (r.get("asset_type", ""), r.get("source_id", "")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8") as handle:
        for row in rows:
            record = {
                "query": make_query(row),
                "answer": {
                    "asset_type": row.get("asset_type"),
                    "source_id": row.get("source_id"),
                    "page_no": int(row.get("page_no") or 0),
                    "title": row.get("title", ""),
                },
            }
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps({"generated": len(rows), "output": str(args.output)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
