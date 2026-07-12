from __future__ import annotations

import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.embedder import Embedder


def fake_settings(**overrides):
    values = {
        "embedding_backend": "hash",
        "embedding_dim": 4,
        "embedding_model_path": "",
        "embedding_device": "",
        "allow_hash_embedding": False,
        "openai_embedding_api_key": "",
        "openai_embedding_base_url": "",
        "openai_embedding_model": "text-embedding-v4",
        "openai_embedding_timeout": 60,
        "openai_embedding_normalize": True,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeEmbeddings:
    def __init__(self, embedding):
        self.embedding = embedding
        self.calls = []

    def create(self, model, input):
        self.calls.append({"model": model, "input": input})
        return SimpleNamespace(data=[SimpleNamespace(embedding=self.embedding)])


class FakeOpenAIClient:
    def __init__(self, embedding):
        self.embeddings = FakeEmbeddings(embedding)


class EmbedderTest(unittest.TestCase):
    def test_hash_backend_returns_configured_dimension(self) -> None:
        with patch("app.embedder.settings", fake_settings(embedding_dim=8)):
            embedding = Embedder().encode_one("hello world")

        self.assertIsNotNone(embedding)
        self.assertEqual(len(embedding), 8)

    def test_openai_compatible_backend_uses_client_and_normalizes(self) -> None:
        client = FakeOpenAIClient([3.0, 4.0])
        with patch(
            "app.embedder.settings",
            fake_settings(
                embedding_backend="openai_compatible",
                embedding_dim=2,
                openai_embedding_api_key="sk-test",
                openai_embedding_base_url="https://example.test/v1",
                openai_embedding_model="text-embedding-v4",
                openai_embedding_normalize=True,
            ),
        ):
            embedding = Embedder(openai_client=client).encode_one("衣服的质量杠杠的")

        self.assertEqual(client.embeddings.calls[0]["model"], "text-embedding-v4")
        self.assertEqual(client.embeddings.calls[0]["input"], "衣服的质量杠杠的")
        self.assertAlmostEqual(embedding[0], 0.6, places=6)
        self.assertAlmostEqual(embedding[1], 0.8, places=6)

    def test_openai_compatible_backend_rejects_dimension_mismatch(self) -> None:
        client = FakeOpenAIClient([1.0, 2.0, 3.0])
        with patch(
            "app.embedder.settings",
            fake_settings(
                embedding_backend="openai_compatible",
                embedding_dim=2,
                openai_embedding_api_key="sk-test",
                openai_embedding_base_url="https://example.test/v1",
            ),
        ):
            embedder = Embedder(openai_client=client)
            with self.assertRaisesRegex(ValueError, "Embedding dimension mismatch"):
                embedder.encode_one("query")

    def test_openai_compatible_backend_rejects_invalid_vector(self) -> None:
        client = FakeOpenAIClient([math.nan, 1.0])
        with patch(
            "app.embedder.settings",
            fake_settings(
                embedding_backend="openai_compatible",
                embedding_dim=2,
                openai_embedding_api_key="sk-test",
                openai_embedding_base_url="https://example.test/v1",
            ),
        ):
            embedding = Embedder(openai_client=client).encode_one("query")

        self.assertIsNone(embedding)


if __name__ == "__main__":
    unittest.main()
