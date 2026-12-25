"""Local embeddings with sentence-transformers (default: BAAI/bge-m3, multilingual)."""

from __future__ import annotations

import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

import anyio

_load_lock = threading.Lock()


@lru_cache(maxsize=2)
def _load_model(model_name: str, device: str) -> Any:
    """Load once per process; the model is large (~2 GB for bge-m3)."""
    with _load_lock:
        from sentence_transformers import SentenceTransformer

        return SentenceTransformer(model_name, device=device)


class SentenceTransformerProvider:
    """Runs the model in a worker thread so the event loop stays responsive.

    bge-m3 needs no query instruction prefix, so queries and passages are encoded
    the same way.
    """

    def __init__(
        self, model_name: str, *, device: str = "cpu", batch_size: int = 32, dimension: int = 1024
    ) -> None:
        self._model_name = model_name
        self._device = device
        self._batch_size = batch_size
        self._dimension = dimension

    @property
    def name(self) -> str:
        """Cache namespace."""
        return f"local:{self._model_name}"

    @property
    def dimension(self) -> int:
        """Expected vector length."""
        return self._dimension

    def _encode(self, texts: list[str]) -> list[list[float]]:
        model = _load_model(self._model_name, self._device)
        vectors = model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        return [list(map(float, vector)) for vector in vectors]

    async def warm_up(self) -> None:
        """Load the model and encode once (the first call pays one-time set-up costs)."""
        await anyio.to_thread.run_sync(self._encode, ["warm up"])

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages."""
        if not texts:
            return []
        return await anyio.to_thread.run_sync(self._encode, list(texts))

    async def embed_query(self, text: str) -> list[float]:
        """Embed one query."""
        return (await self.embed_documents([text]))[0]
