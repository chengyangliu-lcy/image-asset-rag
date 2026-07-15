#!/usr/bin/env python3
"""Evaluate retrieval through the running Image Asset RAG HTTP API."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def search(api_url: str, query: str, top_k: int, asset_type: str | None) -> list[dict]:
    payload = {"query": query, "top_k": top_k, "latest_only": True}
    if asset_type:
        payload["asset_type"] = asset_type
    request = Request(
        api_url.rstrip("/") + "/search",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urlopen(request, timeout=120) as response:
        body = json.loads(response.read().decode("utf-8"))
    return body.get("results", [])


def key(item: dict) -> tuple[str, str, int]:
    return (str(item.get("asset_type", "")), str(item.get("source_id", "")), int(item.get("page_no") or 1))


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate retrieval through the Image Asset RAG API")
    parser.add_argument("--dataset", type=Path, default=Path("data/evaluation/retrieval_queries.jsonl"))
    parser.add_argument("--api-url", default="http://localhost:8020")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--output", type=Path, default=Path("data/evaluation/retrieval_report.json"))
    parser.add_argument("--asset-type", default=None)
    parser.add_argument("--delay", type=float, default=0.0)
    args = parser.parse_args()

    records = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    details: list[dict] = []
    errors = 0
    reciprocal_sum = 0.0
    hits = {1: 0, 3: 0, 5: 0}

    for index, record in enumerate(records, start=1):
        expected = record["answer"]
        expected_key = key(expected)
        result = {"query": record["query"], "answer": expected, "results": []}
        try:
            results = search(args.api_url, record["query"], max(args.top_k, 5), args.asset_type)
            result["results"] = results
            ranks = [rank for rank, item in enumerate(results, start=1) if key(item) == expected_key]
            if ranks:
                rank = ranks[0]
                reciprocal_sum += 1.0 / rank
                result["rank"] = rank
                for cutoff in hits:
                    if rank <= cutoff:
                        hits[cutoff] += 1
            else:
                result["rank"] = None
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError) as exc:
            errors += 1
            result["error"] = f"{type(exc).__name__}: {exc}"
            result["rank"] = None
        details.append(result)
        if args.delay:
            time.sleep(args.delay)
        if index % 25 == 0:
            print(f"processed {index}/{len(records)}")

    total = len(records)
    summary = {
        "total_queries": total,
        "errors": errors,
        "hit_rate_at_1": hits[1] / total if total else 0.0,
        "hit_rate_at_3": hits[3] / total if total else 0.0,
        "hit_rate_at_5": hits[5] / total if total else 0.0,
        "mrr": reciprocal_sum / total if total else 0.0,
        "hits": hits,
    }
    report = {"summary": summary, "queries": details}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"report: {args.output}")


if __name__ == "__main__":
    main()
