from __future__ import annotations

import hashlib
import math
from typing import Iterable

import numpy as np

from app.config import settings


class Embedder:
    def __init__(self) -> None:
        self.backend = settings.embedding_backend
        self.dim = settings.embedding_dim
        self.model = None
        if self.backend == "hash":
            return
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
        if not text or not text.strip():
            return None
        if self.backend == "hash":
            return self._hash_embedding(text)
        emb = self.model.encode(
            text,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        emb = np.asarray(emb, dtype=np.float32).reshape(-1)
        if emb.shape[0] != self.dim:
            raise ValueError(f"Embedding dimension mismatch: {emb.shape[0]} != {self.dim}")
        if not np.isfinite(emb).all() or np.linalg.norm(emb) < 1e-6:
            return None
        return emb.astype(float).tolist()

    def encode_many(self, texts: Iterable[str]) -> list[list[float] | None]:
        return [self.encode_one(text) for text in texts]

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

