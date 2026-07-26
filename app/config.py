from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(PROJECT_ROOT / ".env")


def _env(key: str, default: str) -> str:
    return os.getenv(key, default)


def _env_int(key: str, default: int) -> int:
    try:
        return int(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(key: str, default: float) -> float:
    try:
        return float(os.getenv(key, str(default)))
    except (TypeError, ValueError):
        return default


def _env_bool(key: str, default: bool) -> bool:
    value = os.getenv(key)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    project_root: Path = PROJECT_ROOT

    milvus_host: str = _env("MILVUS_HOST", "localhost")
    milvus_port: int = _env_int("MILVUS_PORT", 19530)
    collection_name: str = _env("IMAGE_RAG_COLLECTION", "image_asset_rag_v2")
    embedding_dim: int = _env_int("EMBEDDING_DIM", 2560)
    index_type: str = _env("MILVUS_INDEX_TYPE", "FLAT")
    metric_type: str = _env("MILVUS_METRIC_TYPE", "COSINE")

    embedding_backend: str = _env("IMAGE_RAG_EMBED_BACKEND", "sentence_transformers")
    embedding_model_path: str = _env("BGE_MODEL_PATH", "/data/music/models/Qwen3-Embedding-4B")
    embedding_device: str = _env("EMBEDDING_DEVICE", "")
    allow_hash_embedding: bool = _env_bool("IMAGE_RAG_ALLOW_HASH_EMBEDDING", False)
    embedding_query_prompt_enabled: bool = _env_bool(
        "IMAGE_RAG_QUERY_PROMPT_ENABLED", True
    )
    embedding_query_prompt: str = _env(
        "IMAGE_RAG_QUERY_PROMPT",
        (
            "Given a short, possibly colloquial Chinese schematic requirement, "
            "retrieve the circuit module whose function and explicit electrical "
            "constraints best satisfy it."
        ),
    )
    openai_embedding_api_key: str = _env(
        "OPENAI_EMBEDDING_API_KEY", _env("DASHSCOPE_API_KEY", "")
    )
    openai_embedding_base_url: str = _env("OPENAI_EMBEDDING_BASE_URL", "")
    openai_embedding_model: str = _env("OPENAI_EMBEDDING_MODEL", "text-embedding-v4")
    openai_embedding_timeout: int = _env_int("OPENAI_EMBEDDING_TIMEOUT", 60)
    openai_embedding_normalize: bool = _env_bool("OPENAI_EMBEDDING_NORMALIZE", True)

    incoming_root: Path = Path(
        _env("IMAGE_RAG_INCOMING_ROOT", str(PROJECT_ROOT / "data" / "incoming"))
    )
    asset_root: Path = Path(
        _env("IMAGE_RAG_ASSET_ROOT", str(PROJECT_ROOT / "data" / "assets"))
    )
    metadata_root: Path = Path(
        _env("IMAGE_RAG_METADATA_ROOT", str(PROJECT_ROOT / "data" / "metadata"))
    )
    manifest_root: Path = Path(
        _env("IMAGE_RAG_MANIFEST_ROOT", str(PROJECT_ROOT / "data" / "manifests"))
    )
    retrieval_profile_path: Path = Path(
        _env(
            "IMAGE_RAG_RETRIEVAL_PROFILE_PATH",
            str(PROJECT_ROOT / "data" / "retrieval" / "asset_retrieval_profiles.jsonl"),
        )
    )
    retrieval_mode: str = _env("IMAGE_RAG_RETRIEVAL_MODE", "hybrid")
    retrieval_candidate_k: int = _env_int("IMAGE_RAG_RETRIEVAL_CANDIDATE_K", 30)
    short_query_dense_weight: float = _env_float(
        "IMAGE_RAG_SHORT_QUERY_DENSE_WEIGHT", 0.80
    )
    long_query_dense_weight: float = _env_float(
        "IMAGE_RAG_LONG_QUERY_DENSE_WEIGHT", 0.20
    )
    rich_query_start_tokens: int = _env_int(
        "IMAGE_RAG_RICH_QUERY_START_TOKENS", 24
    )
    rich_query_full_tokens: int = _env_int(
        "IMAGE_RAG_RICH_QUERY_FULL_TOKENS", 48
    )
    rrf_k: int = _env_int("IMAGE_RAG_RRF_K", 5)
    constraint_match_boost: float = _env_float(
        "IMAGE_RAG_CONSTRAINT_MATCH_BOOST", 0.0
    )
    constraint_conflict_penalty: float = _env_float(
        "IMAGE_RAG_CONSTRAINT_CONFLICT_PENALTY", 0.0
    )
    hybrid_score_threshold: float = _env_float(
        "IMAGE_RAG_HYBRID_SCORE_THRESHOLD", 0.0
    )

    public_base_url: str = _env("PUBLIC_BASE_URL", "http://localhost:8020")
    asset_url_prefix: str = _env("ASSET_URL_PREFIX", "/assets")
    download_url_prefix: str = _env("DOWNLOAD_URL_PREFIX", "/downloads")

    api_host: str = _env("API_HOST", "0.0.0.0")
    api_port: int = _env_int("API_PORT", 8020)

    @property
    def manifest_path(self) -> Path:
        return self.manifest_root / "ingest_manifest.jsonl"

    @property
    def failed_manifest_path(self) -> Path:
        return self.manifest_root / "failed_ingest.jsonl"

    def ensure_dirs(self) -> None:
        for path in [
            self.incoming_root,
            self.asset_root,
            self.metadata_root,
            self.manifest_root,
        ]:
            path.mkdir(parents=True, exist_ok=True)

    def image_url(self, asset_type: str, source_id: str, filename: str) -> str:
        base = self.public_base_url.rstrip("/")
        prefix = "/" + self.asset_url_prefix.strip("/")
        return f"{base}{prefix}/{asset_type}/{source_id}/{filename}"

    def download_url(self, asset_type: str, source_id: str, filename: str) -> str:
        base = self.public_base_url.rstrip("/")
        prefix = "/" + self.download_url_prefix.strip("/")
        return f"{base}{prefix}/{asset_type}/{source_id}/{quote(filename, safe='')}"


settings = Settings()
