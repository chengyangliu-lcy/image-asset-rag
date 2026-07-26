#!/usr/bin/env python3
"""Build auditable retrieval profiles from the original schematic metadata."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.retrieval import (
    ASSET_PROFILE_SCHEMA,
    extract_models,
    extract_negated_phrases,
    extract_packages,
    extract_quantities,
    normalize_text,
    parse_query_intent,
)


NOISE_TERMS = {
    "01",
    "chm",
    "chipsun",
    "schematic",
    "snippets",
    "xxx",
    "编码",
    "测试点ict",
    "测试点fct",
    "test-pad-ict",
    "test-pad-fct",
}
def compact_unique(values: Iterable[Any], *, limit: int | None = None) -> list[str]:
    output: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = re.sub(r"\s+", " ", str(value or "")).strip(" ；,，")
        key = normalize_text(text)
        if not text or key in seen:
            continue
        seen.add(key)
        output.append(text)
        if limit is not None and len(output) >= limit:
            break
    return output


def clean_category(value: Any) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s*/\s*CHM-[^/]+\.SCH\s*$", "", text, flags=re.IGNORECASE)
    return text.strip(" /")


def clean_semantic_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"\bTEST-PAD-(?:ICT|FCT)\b(?:\s*x\d+)?", "", text, flags=re.I)
    text = re.sub(r"\b(?:TP|T|R|C|D|Q|U|CN|J)\d+\b", "", text)
    text = re.sub(r"([,，；])\s*\1+", r"\1", text)
    return re.sub(r"\s+", " ", text).strip(" ,，；")


def is_useful_alias(value: Any) -> bool:
    text = str(value or "").strip()
    normalized = normalize_text(text)
    if len(text) < 2 or len(text) > 60:
        return False
    if "\\" in text or re.search(r"\bCHM-\d{2}-\d{2}-\d{3}\b", text, re.I):
        return False
    if re.search(r"(?:^|[/：:])\d{3}\.sch$", normalized):
        return False
    if normalized.startswith(("名称:chm", "名称：chm", "编码:chm", "编码：chm")):
        return False
    if normalized in NOISE_TERMS or text.isdigit():
        return False
    if re.fullmatch(r"[a-z]?\d{1,3}x?", normalized):
        return False
    if normalized.startswith(("编码:", "编码：")):
        return False
    return True


def is_useful_model(value: str) -> bool:
    token = normalize_text(value).strip("-")
    if not token or token in {
        "res1",
        "dio1",
        "diode",
        "cap1",
        "sop8-0",
        "dip8-0",
    }:
        return False
    if re.match(
        r"^(?:chm-|[a-h]-|com\d|seg\d|scan\d|sda\d|scl\d|gnd|cp-a|d-\d|l-|r-\d|"
        r"pitch|sip|tvs|humi-|rx\d|tx\d|p\d+ke)",
        token,
    ):
        return False
    if re.fullmatch(r"(?:qfn|lqfp|sop|dip|sot|to)\d+[a-z-]*", token):
        return False
    return True


def core_models(
    engineering: dict[str, Any],
    components: list[dict[str, Any]],
) -> tuple[list[str], list[str]]:
    primary_text = "\n".join(
        [
            str(engineering.get("function_summary") or ""),
            str(engineering.get("category") or ""),
            *map(str, (engineering.get("retrieval_keywords") or [])[:25]),
        ]
    )
    metadata_models = [
        model for model in extract_models(primary_text) if is_useful_model(model)
    ]
    component_models: list[str] = []
    for item in components:
        designator = str(item.get("designator") or "").upper()
        if not designator.startswith(("U", "IC")):
            continue
        component_models.extend(
            model
            for model in extract_models(str(item.get("comment") or ""))
            if is_useful_model(model)
        )
    metadata_models = compact_unique(metadata_models, limit=10)
    component_models = compact_unique(component_models, limit=10)
    conflicts: list[str] = []
    compatible = any(
        metadata in component or component in metadata
        for metadata in metadata_models
        for component in component_models
    )
    if metadata_models and component_models and not compatible:
        conflicts.append(
            "metadata models disagree with U/IC component models: "
            f"metadata={metadata_models}, components={component_models}"
        )
        models = component_models
    else:
        models = compact_unique([*component_models, *metadata_models], limit=10)
    return models, conflicts


def source_files(incoming_root: Path) -> list[Path]:
    files: list[Path] = []
    for directory in sorted(incoming_root.iterdir()):
        if not directory.is_dir() or not directory.name.startswith("CHM-"):
            continue
        candidates = sorted(directory.glob("*.json"))
        if len(candidates) != 1:
            raise ValueError(f"{directory}: expected exactly one JSON metadata file")
        files.append(candidates[0])
    if not files:
        raise ValueError(f"{incoming_root}: no schematic assets found")
    return files


def useful_component_terms(components: list[dict[str, Any]]) -> list[str]:
    terms: list[str] = []
    for item in components:
        comment = str(item.get("comment") or "").strip()
        design_item_id = str(item.get("design_item_id") or "").strip()
        for value in (comment, design_item_id):
            normalized = normalize_text(value)
            if not value or normalized.startswith("test-pad"):
                continue
            if re.fullmatch(r"(?:r|c|cap|resistor|n\.c\.?)", normalized):
                continue
            if re.fullmatch(r"\d+(?:\.\d+)?[kmg]?r?(?:±\d+%)?[/\w.-]*", normalized):
                continue
            terms.append(value)
    return compact_unique(terms, limit=30)


def functional_constraint_text(data: dict[str, Any]) -> str:
    engineering = data.get("engineering_description") or {}
    raw = data.get("raw_facts") or {}
    netlist = raw.get("netlist") or {}
    nets: list[str] = []
    for key in ("named_nets", "net_labels", "power_ports"):
        value = netlist.get(key) or []
        if isinstance(value, dict):
            nets.extend(map(str, value.keys()))
        elif isinstance(value, list):
            nets.extend(map(str, value))
    return "\n".join(
        [
            str(engineering.get("function_summary") or ""),
            str(engineering.get("category") or ""),
            *map(str, engineering.get("application_scenarios") or []),
            *nets,
        ]
    )


def primary_identity_text(
    engineering: dict[str, Any],
    components: list[dict[str, Any]],
) -> str:
    primary_components = [
        str(item.get("comment") or "")
        for item in components
        if str(item.get("designator") or "").upper().startswith(("U", "IC"))
    ]
    return "\n".join(
        [
            str(engineering.get("function_summary") or ""),
            str(engineering.get("category") or ""),
            *primary_components,
        ]
    )


def evidence_text(data: dict[str, Any]) -> str:
    engineering = data.get("engineering_description") or {}
    raw = data.get("raw_facts") or {}
    components = raw.get("components_list") or []
    netlist = raw.get("netlist") or {}
    nets: list[str] = []
    for key in ("named_nets", "net_labels", "power_ports"):
        value = netlist.get(key) or []
        if isinstance(value, dict):
            nets.extend(map(str, value.keys()))
        elif isinstance(value, list):
            nets.extend(map(str, value))
    fields: list[Any] = [
        engineering.get("function_summary"),
        engineering.get("function_detail"),
        engineering.get("category"),
        *(engineering.get("application_scenarios") or []),
        *(engineering.get("design_constraints") or []),
        *(engineering.get("retrieval_keywords") or []),
        *(raw.get("visible_notes") or []),
        *nets,
        *useful_component_terms(components),
    ]
    return "\n".join(str(value) for value in fields if value)


def build_profile(
    path: Path,
    generic_summaries: set[str] | None = None,
) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    source_id = str(data.get("module_id") or path.parent.name)
    engineering = data.get("engineering_description") or {}
    raw = data.get("raw_facts") or {}
    components = raw.get("components_list") or []

    category = clean_category(engineering.get("category"))
    summary = str(engineering.get("function_summary") or "").strip()
    if normalize_text(summary) in (generic_summaries or set()) or not summary:
        summary = category or source_id
    family = category or summary

    component_terms = useful_component_terms(components)
    aliases = compact_unique(
        [
            summary,
            family,
            *(engineering.get("retrieval_keywords") or []),
            *component_terms,
        ]
    )
    aliases = [value for value in aliases if is_useful_alias(value)][:20]

    evidence = evidence_text(data)
    models, source_conflicts = core_models(engineering, components)
    if source_conflicts and models:
        classifications = [
            str(value)
            for value in engineering.get("retrieval_keywords") or []
            if re.search(r"类[：:]", str(value))
        ]
        family = f"{models[0]} {classifications[0] if classifications else '电路模块'}"
        aliases = compact_unique([family, *aliases], limit=20)

    broad_intent = parse_query_intent(evidence)
    constraints: dict[str, list[str]] = {
        "packages": list(extract_packages(primary_identity_text(engineering, components))),
        "quantities": list(extract_quantities(functional_constraint_text(data))),
        "counts": list(broad_intent.counts),
    }
    constraints = {key: values for key, values in constraints.items() if values}
    negative_terms = list(extract_negated_phrases(evidence))
    positive_terms = compact_unique(
        [family, *aliases[:10], *component_terms[:10]],
        limit=20,
    )

    detail = clean_semantic_text(engineering.get("function_detail") or "")
    detail = re.split(
        r"该模块包含|识别到的主要网络|主要器件/参数",
        detail,
        maxsplit=1,
    )[0]
    if normalize_text(detail).startswith(normalize_text(engineering.get("function_summary") or "")):
        detail = detail[len(str(engineering.get("function_summary") or "")) :].lstrip("。； ")
    scenarios = [
        value
        for value in compact_unique(engineering.get("application_scenarios") or [], limit=6)
        if normalize_text(value) != "同类功能电路模块复用"
    ][:3]
    semantic_components = [
        value
        for value in component_terms
        if not normalize_text(value).startswith(("test-pad", "n.c."))
    ][:8]
    core_description = "；".join(
        value
        for value in [
            family,
            ("核心型号：" + "、".join(models[:8])) if models else "",
            ("场景：" + "；".join(scenarios)) if scenarios else "",
            detail[:160],
            ("关键器件：" + "、".join(semantic_components)) if semantic_components else "",
        ]
        if value
    )[:450]

    constraint_terms = [
        f"{key}=" + ",".join(values)
        for key, values in sorted(constraints.items())
    ]
    semantic_text = clean_semantic_text("\n".join(
        value
        for value in [
            f"功能：{family}",
            f"说明：{core_description}",
            ("别名：" + "；".join(aliases[:10])) if aliases else "",
            ("明确否定：" + "；".join(negative_terms[:6])) if negative_terms else "",
            ("约束：" + "；".join(constraint_terms)) if constraint_terms else "",
        ]
        if value
    ))[:800]
    lexical_text = "\n".join(
        value
        for value in [
            source_id,
            family,
            core_description,
            "；".join(aliases),
            "；".join(models),
            "；".join(positive_terms),
            "；".join(negative_terms),
            "；".join(constraint_terms),
            "；".join(component_terms),
        ]
        if value
    )[:4000]

    return {
        "schema_version": ASSET_PROFILE_SCHEMA,
        "asset_type": "schematic",
        "source_id": source_id,
        "page_no": 1,
        "function_family": family,
        "short_description": core_description,
        "aliases": aliases,
        "model_numbers": models,
        "positive_terms": positive_terms,
        "negative_terms": negative_terms,
        "constraints": constraints,
        "semantic_text": semantic_text,
        "lexical_text": lexical_text,
        "source_evidence": [
            f"{path.as_posix()}#/engineering_description",
            f"{path.as_posix()}#/raw_facts/components_list",
            f"{path.as_posix()}#/raw_facts/netlist",
        ],
        "source_conflicts": source_conflicts,
        "review_note": "由通用字段优先级、型号/数值正则和冲突检测生成",
    }


def build_profiles(incoming_root: Path) -> list[dict[str, Any]]:
    paths = source_files(incoming_root)
    summary_frequency: Counter[str] = Counter()
    summary_categories: dict[str, set[str]] = {}
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        engineering = data.get("engineering_description") or {}
        summary = normalize_text(engineering.get("function_summary") or "")
        if summary:
            summary_frequency[summary] += 1
            summary_categories.setdefault(summary, set()).add(
                normalize_text(clean_category(engineering.get("category")))
            )
    generic_summaries = {
        summary
        for summary, frequency in summary_frequency.items()
        if len(summary_categories[summary]) >= 5
        and len(summary_categories[summary]) / frequency >= 0.30
    }
    profiles = [
        build_profile(path, generic_summaries=generic_summaries)
        for path in paths
    ]
    ids = [profile["source_id"] for profile in profiles]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate source_id in generated profiles")
    for profile in profiles:
        if not profile["semantic_text"] or len(profile["semantic_text"]) > 800:
            raise ValueError(f"{profile['source_id']}: invalid semantic_text")
        if re.search(r"\b(?:R|C|D|Q|U|TP|T)\d+\b", profile["semantic_text"]):
            raise ValueError(f"{profile['source_id']}: designator leaked into semantic_text")
        if "TEST-PAD" in profile["semantic_text"].upper():
            raise ValueError(f"{profile['source_id']}: test pad leaked into semantic_text")
    return profiles


def serialize_profiles(profiles: list[dict[str, Any]]) -> str:
    return "\n".join(
        json.dumps(profile, ensure_ascii=False, sort_keys=True)
        for profile in profiles
    ) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--incoming-root",
        type=Path,
        default=Path("data/incoming/schematic"),
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/retrieval/asset_retrieval_profiles.jsonl"),
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    profiles = build_profiles(args.incoming_root)
    content = serialize_profiles(profiles)
    if args.check:
        if not args.output.exists() or args.output.read_text(encoding="utf-8") != content:
            raise SystemExit(f"{args.output} is missing or stale")
        print(f"validated {len(profiles)} retrieval profiles")
        return
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(content, encoding="utf-8")
    print(f"wrote {len(profiles)} retrieval profiles to {args.output}")


if __name__ == "__main__":
    main()
