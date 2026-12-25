"""The embedding provider interface."""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Protocol


class EmbeddingError(Exception):
    """The provider failed (after retries)."""


class EmbeddingProvider(Protocol):
    """Turns text into unit-length vectors (so cosine similarity = dot product)."""

    @property
    def name(self) -> str:
        """Stable identifier, e.g. ``local:BAAI/bge-m3``; namespaces the cache."""

    @property
    def dimension(self) -> int:
        """Vector length."""

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages for indexing."""

    async def embed_query(self, text: str) -> list[float]:
        """Embed a search query (some models treat queries differently)."""


def l2_normalize(vector: Sequence[float]) -> list[float]:
    """Scale to unit length; zero vectors are returned unchanged."""
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else list(vector)
