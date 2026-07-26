from __future__ import annotations

import hashlib
import math
from typing import Iterable

import numpy as np

from app.config import settings


class Embedder:
    def __init__(self, openai_client=None) -> None:
        self.backend = settings.embedding_backend
        self.dim = settings.embedding_dim
        self.model = None
        self.client = None
        if self.backend == "hash":
            return
        if self.backend == "openai_compatible":
            self._init_openai_compatible(openai_client)
            return
        if self.backend != "sentence_transformers":
            raise ValueError(
                "Unsupported IMAGE_RAG_EMBED_BACKEND: "
                f"{self.backend}. Expected sentence_transformers, openai_compatible, or hash."
            )
        try:
            from sentence_transformers import SentenceTransformer

            kwargs = {}
            if settings.embedding_device:
                kwargs["device"] = settings.embedding_device
            self.model = SentenceTransformer(settings.embedding_model_path, **kwargs)
        except Exception:
            if settings.allow_hash_embedding:
                self.backend = "hash"
                return
            raise

    def encode_one(self, text: str) -> list[float] | None:
        """Backward-compatible alias for document embeddings."""
        return self.encode_document(text)

    def encode_document(self, text: str) -> list[float] | None:
        return self._encode(text, is_query=False)

    def encode_query(self, text: str) -> list[float] | None:
        return self._encode(text, is_query=True)

    def _encode(self, text: str, *, is_query: bool) -> list[float] | None:
        if not text or not text.strip():
            return None
        if self.backend == "hash":
            return self._hash_embedding(text)
        if self.backend == "openai_compatible":
            return self._openai_embedding(self._query_text(text) if is_query else text)
        kwargs = {
            "convert_to_numpy": True,
            "normalize_embeddings": True,
            "show_progress_bar": False,
        }
        if is_query and getattr(settings, "embedding_query_prompt_enabled", True):
            kwargs["prompt"] = self._query_prompt()
        emb = self.model.encode(text, **kwargs)
        return self._validate_embedding(emb)

    def encode_many(self, texts: Iterable[str]) -> list[list[float] | None]:
        return [self.encode_document(text) for text in texts]

    def _query_prompt(self) -> str:
        task = getattr(settings, "embedding_query_prompt", "").strip()
        return f"Instruct: {task}\nQuery: " if task else ""

    def _query_text(self, text: str) -> str:
        prompt = self._query_prompt()
        return f"{prompt}{text}" if prompt else text

    def _init_openai_compatible(self, openai_client) -> None:
        if not settings.openai_embedding_api_key:
            raise ValueError(
                "OPENAI_EMBEDDING_API_KEY or DASHSCOPE_API_KEY is required "
                "when IMAGE_RAG_EMBED_BACKEND=openai_compatible"
            )
        if not settings.openai_embedding_base_url:
            raise ValueError(
                "OPENAI_EMBEDDING_BASE_URL is required when "
                "IMAGE_RAG_EMBED_BACKEND=openai_compatible"
            )
        if not settings.openai_embedding_model:
            raise ValueError(
                "OPENAI_EMBEDDING_MODEL is required when "
                "IMAGE_RAG_EMBED_BACKEND=openai_compatible"
            )
        if openai_client is not None:
            self.client = openai_client
            return
        from openai import OpenAI

        self.client = OpenAI(
            api_key=settings.openai_embedding_api_key,
            base_url=settings.openai_embedding_base_url,
            timeout=settings.openai_embedding_timeout,
        )

    def _openai_embedding(self, text: str) -> list[float] | None:
        response = self.client.embeddings.create(
            model=settings.openai_embedding_model,
            input=text,
        )
        if not response.data:
            return None
        return self._validate_embedding(
            response.data[0].embedding,
            normalize=settings.openai_embedding_normalize,
        )

    def _validate_embedding(self, embedding, normalize: bool = False) -> list[float] | None:
        emb = np.asarray(embedding, dtype=np.float32).reshape(-1)
        if emb.shape[0] != self.dim:
            raise ValueError(f"Embedding dimension mismatch: {emb.shape[0]} != {self.dim}")
        norm = float(np.linalg.norm(emb))
        if not np.isfinite(emb).all() or norm < 1e-6:
            return None
        if normalize:
            emb = emb / norm
        return emb.astype(float).tolist()

    def _hash_embedding(self, text: str) -> list[float]:
        values = np.zeros(self.dim, dtype=np.float32)
        tokens = [tok for tok in text.replace("\n", " ").split(" ") if tok]
        if not tokens:
            tokens = [text]
        for token in tokens:
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:8], "big") % self.dim
            sign = -1.0 if digest[8] % 2 else 1.0
            values[idx] += sign
        norm = math.sqrt(float(np.dot(values, values)))
        if norm < 1e-6:
            values[0] = 1.0
            norm = 1.0
        return (values / norm).astype(float).tolist()
