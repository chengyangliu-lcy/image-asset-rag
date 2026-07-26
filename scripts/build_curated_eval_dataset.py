#!/usr/bin/env python3
"""Validate hand-authored annotations and serialize the fuzzy retrieval benchmark."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


EXPECTED_ASSETS = 121
EXPECTED_POSITIVE_QUERIES = 242
EXPECTED_NO_ANSWER_QUERIES = 61
SOURCE_ID_RE = re.compile(r"\bCHM-\d{2}-\d{2}-\d{3}\b", re.IGNORECASE)


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def original_assets(root: Path) -> dict[str, tuple[Path, dict[str, Any], str]]:
    assets: dict[str, tuple[Path, dict[str, Any], str]] = {}
    for directory in sorted(root.iterdir()):
        if not directory.is_dir() or not directory.name.startswith("CHM-"):
            continue
        json_files = sorted(directory.glob("*.json"))
        png_files = sorted(directory.glob("*.png"))
        sch_files = sorted(path for path in directory.iterdir() if path.suffix.lower() == ".sch")
        if len(json_files) != 1 or len(png_files) != 1 or len(sch_files) != 1:
            raise ValueError(
                f"{directory}: expected exactly one JSON, PNG, and SCH "
                f"(got {len(json_files)}, {len(png_files)}, {len(sch_files)})"
            )
        raw_text = json_files[0].read_text(encoding="utf-8")
        metadata = json.loads(raw_text)
        if metadata.get("module_id") != directory.name:
            raise ValueError(f"{directory}: module_id does not match directory name")
        assets[directory.name] = (directory, metadata, raw_text)
    return assets


def normalize_query(query: str) -> str:
    return re.sub(r"[\W_]+", "", query.casefold())


def validate_annotations(
    annotations: dict[str, Any],
    assets: dict[str, tuple[Path, dict[str, Any], str]],
) -> None:
    rows = annotations.get("assets")
    negatives = annotations.get("no_answer")
    calibration_sources = annotations.get("calibration_sources")
    if not isinstance(rows, list) or not isinstance(negatives, list):
        raise ValueError("annotations must contain assets and no_answer lists")
    if not isinstance(calibration_sources, list):
        raise ValueError("annotations must contain calibration_sources")
    if len(rows) != EXPECTED_ASSETS:
        raise ValueError(f"expected {EXPECTED_ASSETS} annotated assets, got {len(rows)}")
    if len(negatives) != EXPECTED_NO_ANSWER_QUERIES:
        raise ValueError(
            f"expected {EXPECTED_NO_ANSWER_QUERIES} no-answer queries, got {len(negatives)}"
        )

    annotated_ids = [str(row.get("source_id", "")) for row in rows]
    if len(set(annotated_ids)) != len(annotated_ids):
        raise ValueError("duplicate annotated source_id")
    if set(annotated_ids) != set(assets):
        missing = sorted(set(assets) - set(annotated_ids))
        unknown = sorted(set(annotated_ids) - set(assets))
        raise ValueError(f"annotation coverage mismatch: missing={missing}, unknown={unknown}")
    if len(set(calibration_sources)) != len(calibration_sources):
        raise ValueError("duplicate calibration source")
    if not set(calibration_sources).issubset(assets):
        raise ValueError("calibration_sources contains an unknown source_id")

    all_queries: dict[str, str] = {}
    positive_count = 0
    for row in rows:
        source_id = str(row["source_id"])
        queries = row.get("queries")
        if not isinstance(queries, list) or len(queries) != 2:
            raise ValueError(f"{source_id}: expected exactly two hand-authored queries")
        raw_text = assets[source_id][2]
        for query_row in queries:
            positive_count += 1
            validate_query_row(query_row, source_id, assets, raw_text, all_queries)

    if positive_count != EXPECTED_POSITIVE_QUERIES:
        raise ValueError(
            f"expected {EXPECTED_POSITIVE_QUERIES} positive queries, got {positive_count}"
        )

    for index, query_row in enumerate(negatives, start=1):
        query = validate_query_text(query_row.get("query"), f"no_answer_{index:03d}", all_queries)
        if not query_row.get("tags") or not query_row.get("note"):
            raise ValueError(f"no_answer_{index:03d}: tags and note are required")
        all_queries[normalize_query(query)] = f"no_answer_{index:03d}"


def validate_query_row(
    row: dict[str, Any],
    source_id: str,
    assets: dict[str, tuple[Path, dict[str, Any], str]],
    raw_text: str,
    all_queries: dict[str, str],
) -> None:
    query = validate_query_text(row.get("query"), source_id, all_queries)
    answer_ids = row.get("answer_ids")
    facts = row.get("facts")
    if row.get("style") not in {"natural_short", "colloquial"}:
        raise ValueError(f"{source_id}: unsupported query style")
    if not isinstance(answer_ids, list) or not answer_ids:
        raise ValueError(f"{source_id}: answer_ids must be a non-empty list")
    if source_id not in answer_ids:
        raise ValueError(f"{source_id}: anchor must appear in answer_ids")
    if not set(answer_ids).issubset(assets):
        raise ValueError(f"{source_id}: answer_ids contains an unknown source")
    if len(set(answer_ids)) != len(answer_ids):
        raise ValueError(f"{source_id}: answer_ids contains duplicates")
    if not isinstance(facts, list) or not facts:
        raise ValueError(f"{source_id}: at least one original evidence fact is required")
    for fact in facts:
        if not isinstance(fact, str) or fact not in raw_text:
            raise ValueError(f"{source_id}: evidence fact not found in original JSON: {fact!r}")
    if not row.get("tags"):
        raise ValueError(f"{source_id}: intent tags are required")
    all_queries[normalize_query(query)] = source_id


def validate_query_text(
    value: Any,
    query_id: str,
    all_queries: dict[str, str],
) -> str:
    query = str(value or "").strip()
    if len(query) < 8 or len(query) > 60:
        raise ValueError(f"{query_id}: query length must be between 8 and 60 characters")
    if SOURCE_ID_RE.search(query):
        raise ValueError(f"{query_id}: source_id leakage in query")
    normalized = normalize_query(query)
    if normalized in all_queries:
        raise ValueError(f"{query_id}: duplicate query also used by {all_queries[normalized]}")
    return query


def source_title(metadata: dict[str, Any]) -> str:
    engineering = metadata.get("engineering_description") or {}
    return str(engineering.get("function_summary") or metadata.get("module_id") or "")


def source_category(metadata: dict[str, Any]) -> str:
    engineering = metadata.get("engineering_description") or {}
    category = str(engineering.get("category") or "schematic")
    return re.sub(r"\s*/\s*CHM-[^/]+\.SCH\s*$", "", category, flags=re.IGNORECASE).strip()


def build_records(
    annotations: dict[str, Any],
    assets: dict[str, tuple[Path, dict[str, Any], str]],
    incoming_root: Path,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    calibration_sources = set(annotations["calibration_sources"])
    for annotated in annotations["assets"]:
        source_id = str(annotated["source_id"])
        metadata = assets[source_id][1]
        split = "calibration" if source_id in calibration_sources else "test"
        for index, query_row in enumerate(annotated["queries"], start=1):
            answer_ids = list(query_row["answer_ids"])
            relevant_assets = [
                {
                    "asset_type": "schematic",
                    "source_id": answer_id,
                    "page_no": 1,
                    "grade": 3,
                }
                for answer_id in answer_ids
            ]
            records.append(
                {
                    "query_id": f"fuzzy_{source_id}_{index:02d}",
                    "query": query_row["query"],
                    "dataset": "fuzzy_human",
                    "function_family": annotated.get(
                        "function_family",
                        source_category(metadata),
                    ),
                    "expression_style": query_row["style"],
                    "answer_mode": "exact" if len(answer_ids) == 1 else "set",
                    "difficulty": "hard" if len(answer_ids) > 1 else "medium",
                    "anchor": {
                        "asset_type": "schematic",
                        "source_id": source_id,
                        "page_no": 1,
                        "title": source_title(metadata),
                    },
                    "relevant_assets": relevant_assets,
                    "intent_tags": list(query_row["tags"]),
                    "evidence": {
                        "source_dir": str((incoming_root / source_id).as_posix()),
                        "facts": list(query_row["facts"]),
                    },
                    "annotation_note": "依据原始JSON、PNG和同功能近邻人工标注",
                    "split": split,
                }
            )

    calibration_negative_count = round(EXPECTED_NO_ANSWER_QUERIES * 0.2)
    for index, query_row in enumerate(annotations["no_answer"], start=1):
        records.append(
            {
                "query_id": f"no_answer_{index:03d}",
                "query": query_row["query"],
                "dataset": "fuzzy_human",
                "function_family": "no_answer",
                "expression_style": query_row["style"],
                "answer_mode": "none",
                "difficulty": "hard",
                "anchor": None,
                "relevant_assets": [],
                "intent_tags": list(query_row["tags"]),
                "evidence": {
                    "source_dir": str(incoming_root.as_posix()),
                    "facts": [],
                },
                "annotation_note": query_row["note"],
                "split": "calibration" if index <= calibration_negative_count else "test",
            }
        )
    return records


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Serialize the hand-authored fuzzy retrieval evaluation dataset"
    )
    parser.add_argument(
        "--annotations",
        type=Path,
        default=Path("data/evaluation/manual_fuzzy_annotations.json"),
    )
    parser.add_argument(
        "--incoming-root",
        type=Path,
        default=Path("data/incoming/schematic"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/evaluation/retrieval_queries_fuzzy.jsonl"),
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate annotations without writing the JSONL output",
    )
    args = parser.parse_args()

    annotations = load_json(args.annotations)
    assets = original_assets(args.incoming_root)
    validate_annotations(annotations, assets)
    records = build_records(annotations, assets, args.incoming_root)

    summary = {
        "assets": len(annotations["assets"]),
        "positive_queries": sum(record["answer_mode"] != "none" for record in records),
        "no_answer_queries": sum(record["answer_mode"] == "none" for record in records),
        "exact_queries": sum(record["answer_mode"] == "exact" for record in records),
        "set_queries": sum(record["answer_mode"] == "set" for record in records),
        "calibration_queries": sum(record["split"] == "calibration" for record in records),
        "test_queries": sum(record["split"] == "test" for record in records),
    }
    if not args.check:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records),
            encoding="utf-8",
        )
        summary["output"] = str(args.output)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
