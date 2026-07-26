#!/usr/bin/env python3
"""Evaluate exact, set-valued, and no-answer retrieval queries through the HTTP API."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


CUTOFFS = (1, 3, 5, 10)
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def search_response(
    api_url: str,
    query: str,
    top_k: int,
    asset_type: str | None,
    *,
    retrieval_mode: str | None = None,
    debug: bool = False,
) -> dict[str, Any]:
    payload = {"query": query, "top_k": top_k, "latest_only": True}
    if asset_type:
        payload["asset_type"] = asset_type
    if retrieval_mode:
        payload["retrieval_mode"] = retrieval_mode
    if debug:
        payload["debug"] = True
    request = Request(
        api_url.rstrip("/") + "/search",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        return json.loads(response.read().decode("utf-8"))


def search(
    api_url: str,
    query: str,
    top_k: int,
    asset_type: str | None,
    *,
    retrieval_mode: str | None = None,
) -> list[dict]:
    return search_response(
        api_url,
        query,
        top_k,
        asset_type,
        retrieval_mode=retrieval_mode,
    ).get("results", [])


def key(item: dict) -> tuple[str, str, int]:
    return (
        str(item.get("asset_type", "")),
        str(item.get("source_id", "")),
        int(item.get("page_no") or 1),
    )


def load_records(path: Path) -> list[dict[str, Any]]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return [normalize_record(record, index) for index, record in enumerate(records, start=1)]


def run_metadata(dataset: Path, api_url: str, top_k: int) -> dict[str, Any]:
    metadata: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": str(dataset),
        "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "api_url": api_url,
        "top_k": top_k,
        "evaluator_schema": "retrieval_evaluation.v2",
    }
    try:
        from app.config import settings

        if settings.embedding_backend == "openai_compatible":
            model = settings.openai_embedding_model
        else:
            model = Path(settings.embedding_model_path).name
        metadata.update(
            {
                "collection": settings.collection_name,
                "embedding_backend": settings.embedding_backend,
                "embedding_model": model,
                "embedding_dim": settings.embedding_dim,
                "index_type": settings.index_type,
                "metric_type": settings.metric_type,
            }
        )
    except (ImportError, AttributeError):
        pass
    return metadata


def normalize_record(record: dict[str, Any], index: int) -> dict[str, Any]:
    """Convert the legacy single-answer schema to the richer evaluation schema."""
    normalized = dict(record)
    normalized.setdefault("query_id", f"legacy_{index:04d}")
    normalized.setdefault("dataset", "detailed_legacy")
    normalized.setdefault("expression_style", "detailed")
    normalized.setdefault("difficulty", "detailed")
    normalized.setdefault("split", "test")
    normalized.setdefault("function_family", "legacy")

    if "relevant_assets" not in normalized:
        answer = normalized.get("answer")
        if not isinstance(answer, dict):
            raise ValueError(f"{normalized['query_id']}: missing answer/relevant_assets")
        relevant = dict(answer)
        relevant["grade"] = 3
        normalized["relevant_assets"] = [relevant]
        normalized["anchor"] = answer
        normalized["answer_mode"] = "exact"
    else:
        normalized.setdefault(
            "answer_mode",
            "none" if not normalized["relevant_assets"] else "exact",
        )

    mode = normalized.get("answer_mode")
    if mode not in {"exact", "set", "none"}:
        raise ValueError(f"{normalized['query_id']}: unsupported answer_mode={mode!r}")
    if mode == "none" and normalized["relevant_assets"]:
        raise ValueError(f"{normalized['query_id']}: no-answer query has relevant assets")
    if mode != "none" and not normalized["relevant_assets"]:
        raise ValueError(f"{normalized['query_id']}: positive query has no relevant assets")
    return normalized


def relevance_map(record: dict[str, Any]) -> dict[tuple[str, str, int], int]:
    return {
        key(item): int(item.get("grade", 3))
        for item in record.get("relevant_assets", [])
    }


def apply_threshold(
    results: list[dict],
    threshold: float | None,
    query_confidence: float | None = None,
) -> list[dict]:
    if threshold is None or not results:
        return list(results)
    confidence = (
        float(query_confidence)
        if query_confidence is not None
        else float(results[0].get("score", 0.0))
    )
    if confidence < threshold:
        return []
    return list(results)


def dcg(grades: Iterable[int], cutoff: int) -> float:
    total = 0.0
    for rank, grade in enumerate(list(grades)[:cutoff], start=1):
        total += (2**grade - 1) / math.log2(rank + 1)
    return total


def query_metrics(
    record: dict[str, Any],
    results: list[dict],
) -> dict[str, Any]:
    relevance = relevance_map(record)
    mode = record["answer_mode"]
    is_positive = mode != "none"
    ranked_grades = [relevance.get(key(item), 0) for item in results]
    relevant_ranks = [rank for rank, grade in enumerate(ranked_grades, start=1) if grade > 0]
    first_rank = relevant_ranks[0] if relevant_ranks else None

    metrics: dict[str, Any] = {
        "is_positive": is_positive,
        "returned_any": bool(results),
        "first_relevant_rank": first_rank,
        "reciprocal_rank": (1.0 / first_rank) if first_rank else 0.0,
    }
    for cutoff in CUTOFFS:
        retrieved_relevant = sum(grade > 0 for grade in ranked_grades[:cutoff])
        metrics[f"success_at_{cutoff}"] = bool(first_rank and first_rank <= cutoff)
        metrics[f"precision_at_{cutoff}"] = retrieved_relevant / cutoff
        metrics[f"recall_at_{cutoff}"] = (
            retrieved_relevant / len(relevance) if relevance else 0.0
        )
        ideal_grades = sorted(relevance.values(), reverse=True)
        ideal = dcg(ideal_grades, cutoff)
        metrics[f"ndcg_at_{cutoff}"] = (
            dcg(ranked_grades, cutoff) / ideal if ideal > 0 else 0.0
        )
    return metrics


def safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def f1(precision: float, recall: float) -> float:
    return safe_div(2 * precision * recall, precision + recall)


def classification_metrics(details: list[dict], threshold: float) -> dict[str, float]:
    valid = [detail for detail in details if "error" not in detail]
    tp = fp = tn = fn = 0
    for detail in valid:
        predicted_positive = bool(
            apply_threshold(
                detail["raw_results"],
                threshold,
                detail.get("query_confidence"),
            )
        )
        actual_positive = detail["record"]["answer_mode"] != "none"
        if actual_positive and predicted_positive:
            tp += 1
        elif actual_positive:
            fn += 1
        elif predicted_positive:
            fp += 1
        else:
            tn += 1

    positive_precision = safe_div(tp, tp + fp)
    positive_recall = safe_div(tp, tp + fn)
    negative_precision = safe_div(tn, tn + fn)
    negative_recall = safe_div(tn, tn + fp)
    return {
        "positive_precision": positive_precision,
        "positive_recall": positive_recall,
        "positive_f1": f1(positive_precision, positive_recall),
        "negative_precision": negative_precision,
        "negative_recall": negative_recall,
        "negative_f1": f1(negative_precision, negative_recall),
        "macro_f1": (
            f1(positive_precision, positive_recall)
            + f1(negative_precision, negative_recall)
        )
        / 2,
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
    }


def calibrate_threshold(
    details: list[dict],
    min_positive_recall: float = 0.90,
) -> dict[str, Any]:
    calibration = [
        detail
        for detail in details
        if detail["record"].get("split") == "calibration" and "error" not in detail
    ]
    if not calibration:
        calibration_rows = [
            detail
            for detail in details
            if detail["record"].get("split") == "calibration"
        ]
        first_error = next(
            (detail.get("error") for detail in calibration_rows if detail.get("error")),
            None,
        )
        raise ValueError(
            "threshold calibration requested but no valid calibration records exist; "
            f"rows={len(calibration_rows)}, first_error={first_error}"
        )

    scores = sorted(
        {
            float(
                detail.get("query_confidence")
                if detail.get("query_confidence") is not None
                else item.get("score", 0.0)
            )
            for detail in calibration
            for item in detail["raw_results"][:1]
        }
    )
    if not scores:
        raise ValueError("threshold calibration requires at least one returned score")
    candidates = [scores[0] - 1e-9, *scores, scores[-1] + 1e-9]
    evaluated = [
        {"threshold": threshold, **classification_metrics(calibration, threshold)}
        for threshold in candidates
    ]
    feasible = [
        item
        for item in evaluated
        if item["positive_recall"] >= min_positive_recall
    ]
    pool = feasible or evaluated
    selected = max(
        pool,
        key=lambda item: (
            item["macro_f1"],
            item["negative_recall"],
            item["positive_recall"],
            item["threshold"],
        ),
    )
    return {
        "selected_threshold": selected["threshold"],
        "minimum_positive_recall": min_positive_recall,
        "recall_constraint_satisfied": bool(feasible),
        "selected_metrics": selected,
        "curve": evaluated,
    }


def mean(values: list[float]) -> float:
    return safe_div(sum(values), len(values))


def bootstrap_interval(
    values: list[float],
    *,
    samples: int = 1000,
    seed: int = 20260726,
) -> dict[str, float]:
    if not values:
        return {"low": 0.0, "high": 0.0}
    rng = random.Random(seed)
    means = sorted(
        mean([values[rng.randrange(len(values))] for _ in values])
        for _ in range(samples)
    )
    low_index = int(0.025 * (samples - 1))
    high_index = int(0.975 * (samples - 1))
    return {"low": means[low_index], "high": means[high_index]}


def summarize(details: list[dict], threshold: float | None) -> dict[str, Any]:
    valid = [detail for detail in details if "error" not in detail]
    positives = [
        detail
        for detail in valid
        if detail["record"]["answer_mode"] != "none"
    ]
    exact = [
        detail
        for detail in positives
        if detail["record"]["answer_mode"] == "exact"
    ]
    no_answer = [
        detail
        for detail in valid
        if detail["record"]["answer_mode"] == "none"
    ]

    positive_metrics = [detail["metrics"] for detail in positives]
    exact_metrics = [detail["metrics"] for detail in exact]
    summary: dict[str, Any] = {
        "total_queries": len(details),
        "evaluated_queries": len(valid),
        "errors": len(details) - len(valid),
        "score_threshold": threshold,
        "positive_queries": len(positives),
        "exact_queries": len(exact),
        "set_queries": len(positives) - len(exact),
        "no_answer_queries": len(no_answer),
    }
    for cutoff in CUTOFFS:
        summary[f"success_at_{cutoff}"] = mean(
            [float(item[f"success_at_{cutoff}"]) for item in positive_metrics]
        )
        summary[f"exact_hit_at_{cutoff}"] = mean(
            [float(item[f"success_at_{cutoff}"]) for item in exact_metrics]
        )
        summary[f"precision_at_{cutoff}"] = mean(
            [item[f"precision_at_{cutoff}"] for item in positive_metrics]
        )
        summary[f"recall_at_{cutoff}"] = mean(
            [item[f"recall_at_{cutoff}"] for item in positive_metrics]
        )
        summary[f"ndcg_at_{cutoff}"] = mean(
            [item[f"ndcg_at_{cutoff}"] for item in positive_metrics]
        )
    summary["mrr"] = mean([item["reciprocal_rank"] for item in positive_metrics])
    latencies = [
        float(detail["latency_ms"])
        for detail in valid
        if detail.get("latency_ms") is not None
    ]
    if latencies:
        ordered = sorted(latencies)
        summary["latency_ms"] = {
            "p50": statistics.median(ordered),
            "p95": ordered[min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1)],
            "mean": statistics.mean(ordered),
        }

    stage_names = {
        "dense_candidates": "dense_candidate_recall_at_30",
        "lexical_candidates": "lexical_candidate_recall_at_30",
    }
    stage_hits: dict[str, list[float]] = {metric: [] for metric in stage_names.values()}
    union_hits: list[float] = []
    for detail in positives:
        diagnostics = detail.get("diagnostics") or {}
        relevance = relevance_map(detail["record"])
        stage_key_sets: list[set[tuple[str, str, int]]] = []
        for source_field, metric_name in stage_names.items():
            candidates = diagnostics.get(source_field)
            if not isinstance(candidates, list):
                continue
            candidate_keys = {key(item) for item in candidates[:30]}
            stage_hits[metric_name].append(float(bool(candidate_keys & set(relevance))))
            stage_key_sets.append(candidate_keys)
        if stage_key_sets:
            union = set().union(*stage_key_sets)
            union_hits.append(float(bool(union & set(relevance))))
    for metric_name, values in stage_hits.items():
        if values:
            summary[metric_name] = mean(values)
    if union_hits:
        summary["union_candidate_recall_at_30"] = mean(union_hits)

    false_accepts = sum(detail["metrics"]["returned_any"] for detail in no_answer)
    false_rejects = sum(not detail["metrics"]["returned_any"] for detail in positives)
    summary["correct_reject_rate"] = safe_div(
        len(no_answer) - false_accepts,
        len(no_answer),
    )
    summary["false_accept_rate"] = safe_div(false_accepts, len(no_answer))
    summary["positive_false_reject_rate"] = safe_div(false_rejects, len(positives))
    summary["confidence_intervals_95"] = {
        "success_at_5": bootstrap_interval(
            [float(item["success_at_5"]) for item in positive_metrics]
        ),
        "mrr": bootstrap_interval(
            [item["reciprocal_rank"] for item in positive_metrics]
        ),
        "correct_reject_rate": bootstrap_interval(
            [float(not detail["metrics"]["returned_any"]) for detail in no_answer]
        ),
    }

    # Backward-compatible aliases for the original report consumers.
    summary["hit_rate_at_1"] = summary["success_at_1"]
    summary["hit_rate_at_3"] = summary["success_at_3"]
    summary["hit_rate_at_5"] = summary["success_at_5"]
    summary["hits"] = {
        cutoff: sum(
            bool(item[f"success_at_{cutoff}"])
            for item in positive_metrics
        )
        for cutoff in (1, 3, 5)
    }
    return summary


def slice_summaries(
    details: list[dict],
    threshold: float | None,
) -> dict[str, dict[str, Any]]:
    slices: dict[str, dict[str, list[dict]]] = {
        "answer_mode": defaultdict(list),
        "expression_style": defaultdict(list),
        "difficulty": defaultdict(list),
        "function_family": defaultdict(list),
    }
    for detail in details:
        record = detail["record"]
        for field in slices:
            slices[field][str(record.get(field, "unknown"))].append(detail)
    return {
        field: {
            value: summarize(group, threshold)
            for value, group in sorted(groups.items())
        }
        for field, groups in slices.items()
    }


def detail_for_report(detail: dict) -> dict[str, Any]:
    record = detail["record"]
    output = {
        "query_id": record["query_id"],
        "query": record["query"],
        "answer_mode": record["answer_mode"],
        "split": record.get("split"),
        "function_family": record.get("function_family"),
        "relevant_assets": record.get("relevant_assets", []),
        "results": detail.get("results", []),
        "top_score": (
            float(detail["raw_results"][0].get("score", 0.0))
            if detail.get("raw_results")
            else None
        ),
        "query_confidence": detail.get("query_confidence"),
        "metrics": detail.get("metrics", {}),
        "latency_ms": detail.get("latency_ms"),
    }
    if detail.get("diagnostics") is not None:
        output["diagnostics"] = detail["diagnostics"]
    if record.get("anchor") is not None:
        output["anchor"] = record["anchor"]
    if "error" in detail:
        output["error"] = detail["error"]
    return output


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate retrieval through the Image Asset RAG API"
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=Path("data/evaluation/retrieval_queries.jsonl"),
    )
    parser.add_argument("--api-url", default="http://localhost:8020")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/evaluation/retrieval_report.json"),
    )
    parser.add_argument("--asset-type", default=None)
    parser.add_argument(
        "--retrieval-mode",
        choices=("dense", "hybrid"),
        default=None,
    )
    parser.add_argument(
        "--debug-stages",
        action="store_true",
        help="Request candidate-stage diagnostics and report candidate recall",
    )
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--score-threshold", type=float, default=None)
    parser.add_argument("--calibrate-threshold", action="store_true")
    parser.add_argument("--minimum-positive-recall", type=float, default=0.90)
    args = parser.parse_args()

    if args.score_threshold is not None and args.calibrate_threshold:
        parser.error("--score-threshold and --calibrate-threshold are mutually exclusive")
    if args.top_k < max(CUTOFFS):
        parser.error(f"--top-k must be at least {max(CUTOFFS)}")

    records = load_records(args.dataset)
    details: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        detail: dict[str, Any] = {"record": record, "raw_results": []}
        try:
            started = time.perf_counter()
            response = search_response(
                args.api_url,
                record["query"],
                args.top_k,
                args.asset_type,
                retrieval_mode=args.retrieval_mode,
                debug=args.debug_stages,
            )
            detail["latency_ms"] = (time.perf_counter() - started) * 1000.0
            detail["raw_results"] = response.get("results", [])
            detail["query_confidence"] = response.get("query_confidence")
            if args.debug_stages:
                detail["diagnostics"] = response.get("diagnostics")
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as exc:
            detail["error"] = f"{type(exc).__name__}: {exc}"
        details.append(detail)
        if args.delay:
            time.sleep(args.delay)
        if index % 25 == 0:
            print(f"processed {index}/{len(records)}")

    calibration = None
    threshold = args.score_threshold
    if args.calibrate_threshold:
        calibration = calibrate_threshold(details, args.minimum_positive_recall)
        threshold = float(calibration["selected_threshold"])

    raw_details: list[dict[str, Any]] = []
    for detail in details:
        raw_detail = dict(detail)
        raw_detail["results"] = list(detail.get("raw_results", []))
        raw_detail["metrics"] = (
            query_metrics(detail["record"], raw_detail["results"])
            if "error" not in detail
            else {}
        )
        raw_details.append(raw_detail)

    for detail in details:
        if "error" in detail:
            detail["results"] = []
            detail["metrics"] = {}
            continue
        detail["results"] = apply_threshold(
            detail["raw_results"],
            threshold,
            detail.get("query_confidence"),
        )
        detail["metrics"] = query_metrics(detail["record"], detail["results"])

    by_split: dict[str, list[dict]] = defaultdict(list)
    raw_by_split: dict[str, list[dict]] = defaultdict(list)
    for detail in details:
        by_split[str(detail["record"].get("split", "test"))].append(detail)
    for detail in raw_details:
        raw_by_split[str(detail["record"].get("split", "test"))].append(detail)
    summaries = {
        split: summarize(group, threshold)
        for split, group in sorted(by_split.items())
    }
    raw_summaries = {
        split: summarize(group, None)
        for split, group in sorted(raw_by_split.items())
    }
    primary_group = by_split.get("test") or details
    raw_primary_group = raw_by_split.get("test") or raw_details
    summary = summarize(primary_group, threshold)
    report = {
        "run": run_metadata(args.dataset, args.api_url, args.top_k),
        "summary": summary,
        "summary_unthresholded": summarize(raw_primary_group, None),
        "summaries_by_split": summaries,
        "summaries_by_split_unthresholded": raw_summaries,
        "slices": slice_summaries(primary_group, threshold),
        "threshold_calibration": calibration,
        "queries": [detail_for_report(detail) for detail in details],
    }
    report["run"]["retrieval_mode"] = args.retrieval_mode or "server_default"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"report: {args.output}")


if __name__ == "__main__":
    main()
