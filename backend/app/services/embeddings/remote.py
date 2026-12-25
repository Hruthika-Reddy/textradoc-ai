"""Hosted embeddings: Google Gemini and OpenAI, called over plain HTTPS.

Both are asked for 1024-dimensional output (Matryoshka truncation) so they fit the
same pgvector column as bge-m3. Vectors are re-normalised, because truncated
vectors are no longer unit length.
"""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import Sequence
from typing import Any

import httpx

from app.services.embeddings.base import EmbeddingError, l2_normalize

logger = logging.getLogger(__name__)

_RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})


RATE_LIMIT_ATTEMPTS = 10  # free tiers limit per minute: keep waiting rather than fail
RATE_LIMIT_MIN_DELAY = 10.0
RATE_LIMIT_MAX_DELAY = 70.0


def retry_hint(response: httpx.Response) -> float | None:
    """Seconds the provider asks us to wait: ``Retry-After`` or Gemini's ``retryDelay``."""
    header = response.headers.get("retry-after")
    if header:
        try:
            return float(header)
        except ValueError:
            pass
    try:
        details = response.json().get("error", {}).get("details", [])
    except ValueError:
        return None
    for detail in details if isinstance(details, list) else []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                return None
    return None


async def post_json_with_retry(
    client: httpx.AsyncClient,
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str],
    attempts: int = 4,
    base_delay: float = 1.0,
) -> dict[str, Any]:
    """POST with backoff on 5xx and network errors, and patient waits on rate limits.

    A 429 means the per-minute quota is used up, so short exponential retries would all
    fail: wait as long as the provider asks (at least ``RATE_LIMIT_MIN_DELAY``), for up
    to ``RATE_LIMIT_ATTEMPTS`` tries.
    """
    attempt = 0
    while True:
        attempt += 1
        hint: float | None = None
        rate_limited = False
        try:
            response = await client.post(url, json=payload, headers=headers)
            if response.status_code not in _RETRYABLE_STATUS:
                response.raise_for_status()
                result: dict[str, Any] = response.json()
                return result
            reason = f"HTTP {response.status_code}"
            rate_limited = response.status_code == 429
            if rate_limited:
                hint = retry_hint(response)
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(
                f"embedding request failed: HTTP {exc.response.status_code}"
            ) from exc
        except httpx.TransportError as exc:
            reason = type(exc).__name__
        limit = max(attempts, RATE_LIMIT_ATTEMPTS) if rate_limited else attempts
        if attempt >= limit:
            raise EmbeddingError(f"embedding request failed after {attempt} attempts: {reason}")
        if rate_limited:
            delay = min(max(hint or 0.0, RATE_LIMIT_MIN_DELAY), RATE_LIMIT_MAX_DELAY)
            delay *= 1 + random.random() / 10  # noqa: S311 - jitter
        else:
            delay = base_delay * 2 ** (attempt - 1) * (1 + random.random() / 2)  # noqa: S311
        logger.warning("embedding request retry", extra={"reason": reason, "delay_s": delay})
        await asyncio.sleep(delay)


class GeminiEmbeddingProvider:
    """``models/{model}:batchEmbedContents`` with retrieval task types."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
    MAX_BATCH = 50  # smaller requests spread the free tier's per-minute token quota

    def __init__(
        self, api_key: str, model: str, *, dimension: int = 1024, timeout: float = 60.0
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._dimension = dimension
        self._timeout = timeout

    @property
    def name(self) -> str:
        """Cache namespace."""
        return f"gemini:{self._model}"

    @property
    def dimension(self) -> int:
        """Requested output dimensionality."""
        return self._dimension

    async def _embed(self, texts: Sequence[str], task_type: str) -> list[list[float]]:
        url = f"{self.BASE_URL}/models/{self._model}:batchEmbedContents"
        headers = {"x-goog-api-key": self._api_key}
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for start in range(0, len(texts), self.MAX_BATCH):
                batch = texts[start : start + self.MAX_BATCH]
                payload = {
                    "requests": [
                        {
                            "model": f"models/{self._model}",
                            "content": {"parts": [{"text": text}]},
                            "taskType": task_type,
                            "outputDimensionality": self._dimension,
                        }
                        for text in batch
                    ]
                }
                data = await post_json_with_retry(client, url, payload=payload, headers=headers)
                vectors.extend(l2_normalize(item["values"]) for item in data["embeddings"])
        return vectors

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages (``RETRIEVAL_DOCUMENT``)."""
        return await self._embed(texts, "RETRIEVAL_DOCUMENT") if texts else []

    async def embed_query(self, text: str) -> list[float]:
        """Embed a query (``RETRIEVAL_QUERY``)."""
        return (await self._embed([text], "RETRIEVAL_QUERY"))[0]


class OpenAIEmbeddingProvider:
    """``/v1/embeddings`` with the ``dimensions`` parameter."""

    URL = "https://api.openai.com/v1/embeddings"
    MAX_BATCH = 512

    def __init__(
        self, api_key: str, model: str, *, dimension: int = 1024, timeout: float = 60.0
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._dimension = dimension
        self._timeout = timeout

    @property
    def name(self) -> str:
        """Cache namespace."""
        return f"openai:{self._model}"

    @property
    def dimension(self) -> int:
        """Requested output dimensionality."""
        return self._dimension

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed passages."""
        if not texts:
            return []
        headers = {"Authorization": f"Bearer {self._api_key}"}
        vectors: list[list[float]] = []
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for start in range(0, len(texts), self.MAX_BATCH):
                payload = {
                    "model": self._model,
                    "input": list(texts[start : start + self.MAX_BATCH]),
                    "dimensions": self._dimension,
                }
                data = await post_json_with_retry(
                    client, self.URL, payload=payload, headers=headers
                )
                ordered = sorted(data["data"], key=lambda item: item["index"])
                vectors.extend(l2_normalize(item["embedding"]) for item in ordered)
        return vectors

    async def embed_query(self, text: str) -> list[float]:
        """Embed a query."""
        return (await self.embed_documents([text]))[0]
