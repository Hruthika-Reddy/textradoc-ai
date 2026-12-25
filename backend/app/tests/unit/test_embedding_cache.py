"""Embedding cache: identical text is embedded once."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import pytest

from app.services.embeddings.cache import CachedEmbeddingProvider


class FakeRedis:
    def __init__(self, *, broken: bool = False) -> None:
        self.data: dict[str, bytes] = {}
        self.broken = broken

    async def mget(self, keys: list[str]) -> list[bytes | None]:
        if self.broken:
            raise ConnectionError("redis down")
        return [self.data.get(k) for k in keys]

    def pipeline(self, transaction: bool = False) -> Any:
        redis = self

        class Pipe:
            def __init__(self) -> None:
                self.ops: list[tuple[str, bytes]] = []

            def set(self, key: str, value: bytes, ex: int) -> None:
                self.ops.append((key, value))

            async def execute(self) -> None:
                if redis.broken:
                    raise ConnectionError("redis down")
                redis.data.update(self.ops)

        return Pipe()


class CountingEmbedder:
    name = "fake"
    dimension = 3

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [[float(len(t)), 0.5, 0.25] for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        self.calls.append([text])
        return [1.0, 0.0, 0.0]


async def test_cache_hits_skip_the_model() -> None:
    inner, redis = CountingEmbedder(), FakeRedis()
    cached = CachedEmbeddingProvider(inner, redis, ttl_seconds=60)

    first = await cached.embed_documents(["alpha", "beta"])
    second = await cached.embed_documents(["beta", "gamma", "alpha"])

    assert first == [[5.0, 0.5, 0.25], [4.0, 0.5, 0.25]]
    assert second == [[4.0, 0.5, 0.25], [5.0, 0.5, 0.25], [5.0, 0.5, 0.25]]
    assert inner.calls == [["alpha", "beta"], ["gamma"]]


async def test_query_and_document_vectors_are_cached_separately() -> None:
    inner = CountingEmbedder()
    cached = CachedEmbeddingProvider(inner, FakeRedis(), ttl_seconds=60)
    await cached.embed_documents(["same"])
    assert await cached.embed_query("same") == pytest.approx([1.0, 0.0, 0.0])
    assert len(inner.calls) == 2


async def test_cache_outage_falls_back_to_the_model() -> None:
    inner = CountingEmbedder()
    cached = CachedEmbeddingProvider(inner, FakeRedis(broken=True), ttl_seconds=60)
    assert await cached.embed_documents(["x"]) == [[1.0, 0.5, 0.25]]
