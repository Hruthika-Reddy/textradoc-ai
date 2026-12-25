"""Embedding cache keyed by content hash.

Re-uploading, reprocessing or sharing identical text across documents never pays for
the same embedding twice. Vectors are stored as packed float32 (4 KB for 1024 dims).
"""

from __future__ import annotations

import hashlib
import logging
from array import array
from collections.abc import Sequence
from typing import Any

from app.services.embeddings.base import EmbeddingProvider

logger = logging.getLogger(__name__)


def _pack(vector: Sequence[float]) -> bytes:
    return array("f", vector).tobytes()


def _unpack(raw: bytes) -> list[float]:
    values = array("f")
    values.frombytes(raw)
    return values.tolist()


class CachedEmbeddingProvider:
    """Read-through cache in front of any provider. Cache failures fall back to the model.

    ``redis`` must be a client created with ``decode_responses=False``.
    """

    def __init__(self, inner: EmbeddingProvider, redis: Any, *, ttl_seconds: int) -> None:
        self._inner = inner
        self._redis = redis
        self._ttl = ttl_seconds

    async def warm_up(self) -> None:
        """Load the wrapped model, if it is a local one."""
        warm_up = getattr(self._inner, "warm_up", None)
        if warm_up is not None:
            await warm_up()

    @property
    def name(self) -> str:
        """Same identity as the wrapped provider."""
        return self._inner.name

    @property
    def dimension(self) -> int:
        """Same dimension as the wrapped provider."""
        return self._inner.dimension

    def _key(self, text: str, kind: str) -> str:
        digest = hashlib.sha256(text.encode()).hexdigest()
        return f"documind:emb:{self._inner.name}:{self.dimension}:{kind}:{digest}"

    async def _cached(self, texts: Sequence[str], kind: str) -> list[list[float]]:
        keys = [self._key(text, kind) for text in texts]
        try:
            hits: list[bytes | None] = await self._redis.mget(keys)
        except Exception:
            logger.warning("embedding cache read failed", exc_info=True)
            hits = [None] * len(texts)

        results: list[list[float] | None] = [_unpack(h) if h else None for h in hits]
        missing = [i for i, vector in enumerate(results) if vector is None]
        if missing:
            texts_to_embed = [texts[i] for i in missing]
            if kind == "query":
                fresh = [await self._inner.embed_query(texts_to_embed[0])]
            else:
                fresh = await self._inner.embed_documents(texts_to_embed)
            for i, vector in zip(missing, fresh, strict=True):
                results[i] = vector
            try:
                pipe = self._redis.pipeline(transaction=False)
                for i, vector in zip(missing, fresh, strict=True):
                    pipe.set(keys[i], _pack(vector), ex=self._ttl)
                await pipe.execute()
            except Exception:
                logger.warning("embedding cache write failed", exc_info=True)
        return [vector for vector in results if vector is not None]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages, reusing cached vectors."""
        return await self._cached(texts, "doc") if texts else []

    async def embed_query(self, text: str) -> list[float]:
        """Embed a query, reusing a cached vector."""
        return (await self._cached([text], "query"))[0]
