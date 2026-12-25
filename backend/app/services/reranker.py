"""Cross-encoder re-ranking (default: BAAI/bge-reranker-v2-m3, multilingual).

A cross-encoder reads the question and a passage *together*, so it judges relevance
far better than comparing two independent embeddings. It is too slow to run over the
whole corpus, which is why it only re-orders the top fused candidates.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, Protocol

import anyio

_load_lock = threading.Lock()


class Reranker(Protocol):
    """Scores passages against a query; higher is more relevant, in [0, 1]."""

    @property
    def name(self) -> str:
        """Model id (stored with evaluation runs)."""

    async def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """One relevance probability per passage, in input order."""


@lru_cache(maxsize=1)
def _load_model(model_name: str, device: str) -> Any:
    """Load once per process (~2 GB for bge-reranker-v2-m3)."""
    with _load_lock:
        from sentence_transformers import CrossEncoder

        return CrossEncoder(model_name, device=device, max_length=512)


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x)) if x >= 0 else math.exp(x) / (1.0 + math.exp(x))


class CrossEncoderReranker:
    """sentence-transformers ``CrossEncoder``; inference runs in a worker thread."""

    def __init__(self, model_name: str, *, device: str = "cpu", batch_size: int = 16) -> None:
        self._model_name = model_name
        self._device = device
        self._batch_size = batch_size

    @property
    def name(self) -> str:
        """Model id."""
        return self._model_name

    def _predict(self, query: str, passages: list[str]) -> list[float]:
        model = _load_model(self._model_name, self._device)
        raw = model.predict(
            [(query, passage) for passage in passages],
            batch_size=self._batch_size,
            show_progress_bar=False,
        )
        scores = [float(value) for value in raw]
        # Depending on the library version the output is a logit or a probability.
        if any(s < 0.0 or s > 1.0 for s in scores):
            scores = [_sigmoid(s) for s in scores]
        return scores

    async def warm_up(self) -> None:
        """Load the model and run one prediction (the first one pays one-time set-up
        costs), so the first question after a restart is as fast as the rest."""
        await anyio.to_thread.run_sync(self._predict, "warm up", ["warm up"])

    async def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """Relevance probabilities."""
        if not passages:
            return []
        return await anyio.to_thread.run_sync(self._predict, query, list(passages))
