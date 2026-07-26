from __future__ import annotations

import json
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from app.config import settings


ASSET_PROFILE_SCHEMA = "asset_retrieval_profile.v1"
MODEL_RE = re.compile(
    r"(?<![a-z0-9-])(?=[a-z0-9-]*[a-z])(?=[a-z0-9-]*\d)"
    r"[a-z][a-z0-9-]{2,}(?![a-z0-9-])"
)
PACKAGE_RE = re.compile(
    r"(?<![a-z0-9])(?:sop|dip|sot|to|qfn|lqfp|tssop|ssop|dfn)[- ]?\d+"
    r"(?:-\d+)?(?![.a-z0-9])",
    re.IGNORECASE,
)
QUANTITY_RE = re.compile(
    r"(?<![a-z0-9])(\d+(?:\.\d+)?)\s*"
    r"(mv|v|ma|a|w|mw|ohm|kohm|mohm|hz|khz|mhz|uf|nf|pf|uh|mh)"
    r"(?![a-z0-9])",
    re.IGNORECASE,
)
COUNT_RE = re.compile(r"(?<!\d)(\d{1,4})\s*(路|位|键|组|相)")
NEGATED_PHRASE_RE = re.compile(
    r"(?:不要|不需要|不带|无需|免(?:除)?|别再|没有|不用|不支持)"
    r"\s*([^，。；,;]{1,20})"
)
CN_NUMBER_RE = re.compile(
    r"([零〇一二两三四五六七八九十百千]+)"
    r"(?:点([零〇一二三四五六七八九]+))?"
    r"(?=\s*(?:伏|毫伏|毫安|安|瓦|路|位|键|组|相))"
)
CN_DECIMAL_RE = re.compile(
    r"([零〇一二两三四五六七八九十百千]+)"
    r"点([零〇一二三四五六七八九]+)"
)
CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}
GENERIC_MODEL_TOKENS = {
    "mcu",
    "led",
    "rgb",
    "ntc",
    "emc",
}
NEGATION_STOP_TOKENS = {
    "的",
    "了",
    "方案",
    "电路",
    "模块",
    "功能",
    "需要",
    "再",
}


def _cn_integer(text: str) -> int:
    if not any(char in CN_UNITS for char in text):
        return int("".join(str(CN_DIGITS[char]) for char in text))
    total = 0
    current = 0
    for char in text:
        if char in CN_DIGITS:
            current = CN_DIGITS[char]
            continue
        unit = CN_UNITS[char]
        total += (current or 1) * unit
        current = 0
    return total + current


def _replace_cn_number(match: re.Match[str]) -> str:
    integer = _cn_integer(match.group(1))
    fraction = match.group(2)
    if not fraction:
        return str(integer)
    decimals = "".join(str(CN_DIGITS[char]) for char in fraction)
    return f"{integer}.{decimals}"


def _replace_cn_decimal(match: re.Match[str]) -> str:
    integer = _cn_integer(match.group(1))
    decimals = "".join(str(CN_DIGITS[char]) for char in match.group(2))
    return f"{integer}.{decimals}"


def normalize_text(text: str) -> str:
    value = unicodedata.normalize("NFKC", str(text or "")).casefold()
    value = CN_DECIMAL_RE.sub(_replace_cn_decimal, value)
    value = CN_NUMBER_RE.sub(_replace_cn_number, value)
    replacements = (
        (r"(?<=\d)\s*毫伏", "mv"),
        (r"(?<=\d)\s*伏", "v"),
        (r"(?<=\d)\s*毫安", "ma"),
        (r"(?<=\d)\s*安", "a"),
        (r"(?<=\d)\s*瓦", "w"),
        (r"(?<![a-z0-9])d-?pak(?![a-z0-9])", "to-252"),
    )
    for pattern, replacement in replacements:
        value = re.sub(pattern, replacement, value)
    value = re.sub(
        r"\b(sop|dip|sot|to|qfn|lqfp|tssop|ssop|dfn)[- ]+(\d)",
        r"\1\2",
        value,
    )
    return re.sub(r"\s+", " ", value).strip()


def tokenize(text: str) -> list[str]:
    value = normalize_text(text)
    tokens: list[str] = []
    for match in re.finditer(r"[a-z0-9]+(?:[.-][a-z0-9]+)*|[\u4e00-\u9fff]+", value):
        token = match.group(0)
        if "\u4e00" <= token[0] <= "\u9fff":
            if len(token) <= 4:
                tokens.append(token)
            tokens.extend(token[index : index + 2] for index in range(len(token) - 1))
        else:
            tokens.append(token)
    return tokens


def extract_packages(text: str) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                re.sub(r"[- ]", "", match.group(0).casefold())
                for match in PACKAGE_RE.finditer(normalize_text(text))
            }
        )
    )


def extract_quantities(text: str) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                f"{float(value):g}{unit.casefold()}"
                for value, unit in QUANTITY_RE.findall(normalize_text(text))
            }
        )
    )


def extract_models(text: str) -> tuple[str, ...]:
    value = normalize_text(text)
    packages = {re.sub(r"[- ]", "", item) for item in extract_packages(value)}
    models = {
        token.strip("-")
        for token in MODEL_RE.findall(value)
        if token.strip("-") not in GENERIC_MODEL_TOKENS
        and re.sub(r"[- ]", "", token.strip("-")) not in packages
        and not token.startswith("chm-")
    }
    return tuple(sorted(models))


def extract_negated_phrases(text: str) -> tuple[str, ...]:
    phrases = {
        normalize_text(match.group(1)).strip()
        for match in NEGATED_PHRASE_RE.finditer(normalize_text(text))
    }
    return tuple(sorted(phrase for phrase in phrases if phrase))


@dataclass(frozen=True)
class QueryIntent:
    original_text: str
    normalized_text: str
    lexical_tokens: tuple[str, ...]
    model_numbers: tuple[str, ...]
    packages: tuple[str, ...]
    quantities: tuple[str, ...]
    counts: tuple[str, ...]
    forbidden_phrases: tuple[str, ...]

    @property
    def explicit_constraint_count(self) -> int:
        return (
            len(self.model_numbers)
            + len(self.packages)
            + len(self.quantities)
            + len(self.counts)
            + len(self.forbidden_phrases)
        )


def parse_query_intent(text: str) -> QueryIntent:
    normalized = normalize_text(text)
    packages = extract_packages(normalized)
    return QueryIntent(
        original_text=text,
        normalized_text=normalized,
        lexical_tokens=tuple(tokenize(normalized)),
        model_numbers=tuple(sorted(set(extract_models(normalized)) - set(packages))),
        packages=packages,
        quantities=extract_quantities(normalized),
        counts=tuple(
            sorted({f"{value}{unit}" for value, unit in COUNT_RE.findall(normalized)})
        ),
        forbidden_phrases=extract_negated_phrases(normalized),
    )


def adaptive_dense_weight(intent: QueryIntent) -> float:
    """Prefer semantics for short queries and exact terms for information-rich ones."""
    transition_span = max(
        1,
        settings.rich_query_full_tokens - settings.rich_query_start_tokens,
    )
    rich_query_ratio = max(
        0.0,
        min(
            1.0,
            (
                len(intent.lexical_tokens)
                - settings.rich_query_start_tokens
            )
            / transition_span,
        ),
    )
    return settings.short_query_dense_weight + (
        settings.long_query_dense_weight - settings.short_query_dense_weight
    ) * rich_query_ratio


@dataclass(frozen=True)
class AssetRetrievalProfile:
    asset_type: str
    source_id: str
    page_no: int
    function_family: str
    short_description: str
    aliases: tuple[str, ...] = ()
    model_numbers: tuple[str, ...] = ()
    positive_terms: tuple[str, ...] = ()
    negative_terms: tuple[str, ...] = ()
    constraints: dict[str, tuple[str, ...]] = field(default_factory=dict)
    semantic_text: str = ""
    lexical_text: str = ""
    source_evidence: tuple[str, ...] = ()
    source_conflicts: tuple[str, ...] = ()

    @property
    def key(self) -> tuple[str, str, int]:
        return self.asset_type, self.source_id, self.page_no

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AssetRetrievalProfile":
        if data.get("schema_version") != ASSET_PROFILE_SCHEMA:
            raise ValueError(f"{data.get('source_id')}: unsupported retrieval profile schema")
        constraints = {
            str(key): tuple(map(str, values))
            for key, values in (data.get("constraints") or {}).items()
        }
        return cls(
            asset_type=str(data.get("asset_type") or "schematic"),
            source_id=str(data["source_id"]),
            page_no=int(data.get("page_no") or 1),
            function_family=str(data.get("function_family") or ""),
            short_description=str(data.get("short_description") or ""),
            aliases=tuple(map(str, data.get("aliases") or [])),
            model_numbers=tuple(map(str, data.get("model_numbers") or [])),
            positive_terms=tuple(map(str, data.get("positive_terms") or [])),
            negative_terms=tuple(map(str, data.get("negative_terms") or [])),
            constraints=constraints,
            semantic_text=str(data.get("semantic_text") or ""),
            lexical_text=str(data.get("lexical_text") or ""),
            source_evidence=tuple(map(str, data.get("source_evidence") or [])),
            source_conflicts=tuple(map(str, data.get("source_conflicts") or [])),
        )


def load_profiles(path: Path) -> list[AssetRetrievalProfile]:
    if not path.exists():
        return []
    profiles: list[AssetRetrievalProfile] = []
    seen: set[tuple[str, str, int]] = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        profile = AssetRetrievalProfile.from_dict(json.loads(line))
        if profile.key in seen:
            raise ValueError(f"{path}:{line_number}: duplicate profile {profile.key}")
        if not profile.semantic_text or not profile.lexical_text:
            raise ValueError(f"{path}:{line_number}: missing semantic/lexical text")
        seen.add(profile.key)
        profiles.append(profile)
    return profiles


def load_profile_map(
    path: Path | None = None,
) -> dict[tuple[str, str, int], AssetRetrievalProfile]:
    return {
        profile.key: profile
        for profile in load_profiles(path or settings.retrieval_profile_path)
    }


class BM25Index:
    def __init__(self, profiles: Iterable[AssetRetrievalProfile]) -> None:
        self.profiles = list(profiles)
        self.documents = [tokenize(profile.lexical_text) for profile in self.profiles]
        self.term_counts = [Counter(document) for document in self.documents]
        self.lengths = [len(document) for document in self.documents]
        self.average_length = (
            sum(self.lengths) / len(self.lengths) if self.lengths else 1.0
        )
        document_frequency: Counter[str] = Counter()
        for document in self.documents:
            document_frequency.update(set(document))
        total = len(self.documents)
        self.idf = {
            term: math.log(1.0 + (total - frequency + 0.5) / (frequency + 0.5))
            for term, frequency in document_frequency.items()
        }

    def search(self, query: str, limit: int) -> list[tuple[AssetRetrievalProfile, float]]:
        query_terms = tokenize(query)
        if not query_terms or not self.profiles:
            return []
        scores: list[tuple[AssetRetrievalProfile, float]] = []
        k1 = 1.5
        b = 0.75
        for profile, counts, length in zip(self.profiles, self.term_counts, self.lengths):
            score = 0.0
            for term in query_terms:
                frequency = counts.get(term, 0)
                if not frequency:
                    continue
                denominator = frequency + k1 * (
                    1.0 - b + b * length / self.average_length
                )
                score += self.idf.get(term, 0.0) * frequency * (k1 + 1.0) / denominator
            if score > 0:
                scores.append((profile, score))
        return sorted(scores, key=lambda item: (-item[1], item[0].source_id))[:limit]


@dataclass
class ConstraintAssessment:
    matches: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)

    @property
    def coverage(self) -> float:
        known = len(self.matches) + len(self.conflicts)
        return len(self.matches) / known if known else 0.5


def _normalized_set(values: Iterable[str]) -> set[str]:
    return {normalize_text(value) for value in values if str(value).strip()}


def model_sets_match(requested: Iterable[str], available: Iterable[str]) -> bool:
    return any(
        request == candidate
        or (min(len(request), len(candidate)) >= 5 and request in candidate)
        or (min(len(request), len(candidate)) >= 5 and candidate in request)
        for request in requested
        for candidate in available
    )


def assess_constraints(
    intent: QueryIntent,
    profile: AssetRetrievalProfile | None,
) -> ConstraintAssessment:
    assessment = ConstraintAssessment()
    if profile is None:
        assessment.unknown.append("profile")
        return assessment

    profile_models = _normalized_set(profile.model_numbers)
    if intent.model_numbers:
        if model_sets_match(intent.model_numbers, profile_models):
            assessment.matches.append("model")
        elif profile_models:
            assessment.conflicts.append("model")
        else:
            assessment.unknown.append("model")

    checks = {
        "package": (set(intent.packages), _normalized_set(profile.constraints.get("packages", ()))),
        "quantity": (
            set(intent.quantities),
            _normalized_set(profile.constraints.get("quantities", ())),
        ),
        "count": (set(intent.counts), _normalized_set(profile.constraints.get("counts", ()))),
    }
    for name, (requested, available) in checks.items():
        if not requested:
            continue
        if not available:
            assessment.unknown.append(name)
        elif requested.issubset(available):
            assessment.matches.append(name)
        elif requested.isdisjoint(available):
            assessment.conflicts.append(name)
        else:
            assessment.unknown.append(name)

    lexical_tokens = set(tokenize(profile.lexical_text))
    negative_terms = _normalized_set(profile.negative_terms)
    for phrase in intent.forbidden_phrases:
        phrase_tokens = {
            token for token in tokenize(phrase) if token not in NEGATION_STOP_TOKENS
        }
        if normalize_text(phrase) in negative_terms:
            assessment.matches.append(f"forbidden:{phrase}")
        elif phrase_tokens and phrase_tokens.issubset(lexical_tokens):
            assessment.conflicts.append(f"forbidden:{phrase}")
        else:
            assessment.unknown.append(f"forbidden:{phrase}")
    return assessment


class HybridRetriever:
    def __init__(self, embedder: Any, store: Any, profile_path: Path | None = None) -> None:
        self.embedder = embedder
        self.store = store
        self.profiles = load_profiles(profile_path or settings.retrieval_profile_path)
        self.profile_by_key = {profile.key: profile for profile in self.profiles}
        self.lexical = BM25Index(self.profiles)

    def search(
        self,
        query: str,
        *,
        top_k: int,
        asset_type: str | None,
        latest_only: bool,
        score_threshold: float | None,
        debug: bool,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        candidate_k = max(top_k, settings.retrieval_candidate_k)
        vector = self.embedder.encode_query(query)
        if vector is None:
            raise ValueError("Query embedding failed")
        dense_results = self.store.search(
            query_embedding=vector,
            top_k=candidate_k,
            asset_type=asset_type,
            latest_only=latest_only,
            score_threshold=None,
        )
        query_confidence = (
            float(dense_results[0].get("score") or 0.0)
            if dense_results
            else 0.0
        )
        lexical_results = [
            item
            for item in self.lexical.search(query, candidate_k)
            if not asset_type or item[0].asset_type == asset_type
        ]

        dense_by_key: dict[tuple[str, str, int], dict[str, Any]] = {}
        dense_rank: dict[tuple[str, str, int], int] = {}
        for rank, item in enumerate(dense_results, start=1):
            candidate_key = (
                str(item.get("asset_type") or ""),
                str(item.get("source_id") or ""),
                int(item.get("page_no") or 1),
            )
            dense_by_key[candidate_key] = item
            dense_rank[candidate_key] = rank

        lexical_rank = {profile.key: rank for rank, (profile, _) in enumerate(lexical_results, 1)}
        lexical_score = {profile.key: score for profile, score in lexical_results}
        missing_keys = [key for key in lexical_rank if key not in dense_by_key]
        if missing_keys:
            for item in self.store.fetch_latest_assets(missing_keys):
                candidate_key = (
                    str(item.get("asset_type") or ""),
                    str(item.get("source_id") or ""),
                    int(item.get("page_no") or 1),
                )
                dense_by_key[candidate_key] = item

        all_keys = set(dense_rank) | set(lexical_rank)
        top_lexical = max(lexical_score.values(), default=0.0)
        intent = parse_query_intent(query)
        ranked: list[dict[str, Any]] = []
        token_count = len(intent.lexical_tokens)
        dense_weight = adaptive_dense_weight(intent)
        lexical_weight = 1.0 - dense_weight
        rrf_scores: dict[tuple[str, str, int], float] = {}
        for candidate_key in all_keys:
            score = 0.0
            if dense_rank.get(candidate_key):
                score += dense_weight / (
                    settings.rrf_k + dense_rank[candidate_key]
                )
            if lexical_rank.get(candidate_key):
                score += lexical_weight / (
                    settings.rrf_k + lexical_rank[candidate_key]
                )
            rrf_scores[candidate_key] = score
        top_rrf = max(rrf_scores.values(), default=1.0)

        for candidate_key in all_keys:
            item = dict(dense_by_key.get(candidate_key) or {})
            if not item:
                continue
            profile = self.profile_by_key.get(candidate_key)
            assessment = assess_constraints(intent, profile)
            dense_position = dense_rank.get(candidate_key)
            lexical_position = lexical_rank.get(candidate_key)
            rrf_normalized = rrf_scores[candidate_key] / top_rrf
            lexical_normalized = (
                lexical_score.get(candidate_key, 0.0) / top_lexical if top_lexical else 0.0
            )
            dense_score = float(item.get("score") or 0.0)
            constraint_boost = (
                settings.constraint_match_boost * len(assessment.matches)
            )
            conflict_penalty = (
                settings.constraint_conflict_penalty * len(assessment.conflicts)
            )
            ranking_score = rrf_normalized + constraint_boost - conflict_penalty
            confidence = (
                0.62 * max(0.0, min(1.0, (dense_score - 0.30) / 0.55))
                + 0.23 * lexical_normalized
                + 0.15 * assessment.coverage
                - conflict_penalty
            )
            item["score"] = max(0.0, min(1.0, confidence))
            item["_ranking_score"] = ranking_score
            item["_dense_score"] = dense_score
            item["_dense_rank"] = dense_position
            item["_bm25_score"] = lexical_score.get(candidate_key, 0.0)
            item["_bm25_rank"] = lexical_position
            item["_constraint_matches"] = assessment.matches
            item["_constraint_conflicts"] = assessment.conflicts
            item["_constraint_unknown"] = assessment.unknown
            ranked.append(item)

        ranked.sort(
            key=lambda item: (
                -float(item["_ranking_score"]),
                -float(item["_dense_score"]),
                str(item.get("source_id") or ""),
            )
        )
        threshold = (
            settings.hybrid_score_threshold
            if score_threshold is None
            else float(score_threshold)
        )
        output = (
            ranked[:top_k]
            if ranked and query_confidence >= threshold
            else []
        )
        for final_rank, item in enumerate(output, start=1):
            if debug:
                item["debug"] = {
                    "final_rank": final_rank,
                    "ranking_score": item["_ranking_score"],
                    "dense_score": item["_dense_score"],
                    "dense_rank": item["_dense_rank"],
                    "bm25_score": item["_bm25_score"],
                    "bm25_rank": item["_bm25_rank"],
                    "query_token_count": token_count,
                    "dense_weight": dense_weight,
                    "constraint_matches": item["_constraint_matches"],
                    "constraint_conflicts": item["_constraint_conflicts"],
                    "constraint_unknown": item["_constraint_unknown"],
                }
            for field_name in list(item):
                if field_name.startswith("_"):
                    item.pop(field_name, None)

        diagnostics = {
            "mode": "hybrid",
            "candidate_k": candidate_k,
            "query_confidence": query_confidence,
            "dense_candidates": [
                {
                    "asset_type": key[0],
                    "source_id": key[1],
                    "page_no": key[2],
                    "rank": rank,
                }
                for key, rank in sorted(dense_rank.items(), key=lambda item: item[1])
            ],
            "lexical_candidates": [
                {
                    "asset_type": key[0],
                    "source_id": key[1],
                    "page_no": key[2],
                    "rank": rank,
                }
                for key, rank in sorted(lexical_rank.items(), key=lambda item: item[1])
            ],
            "query_intent": {
                "normalized_text": intent.normalized_text,
                "model_numbers": intent.model_numbers,
                "packages": intent.packages,
                "quantities": intent.quantities,
                "counts": intent.counts,
                "forbidden_phrases": intent.forbidden_phrases,
            },
        }
        return output, diagnostics
