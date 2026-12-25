"""Semantic answer cache in Redis.

A new question is answered from the cache when its embedding is at least
``similarity`` (cosine) close to a recently answered question in the same
*namespace*. The namespace hashes everything that can change the answer:

* the workspace and the search filters (document ids, file types, dates);
* the reply language;
* a fingerprint of the workspace's documents (count and latest change). Uploading,
  finishing ingestion, reprocessing or deleting a document changes it, so stale
  answers are never served: their namespace is simply no longer looked up and
  expires on its own.

Every member of a workspace can read all of its documents, so sharing answers
between members does not leak anything; access is still checked before the cache
is consulted. Only found, grounded answers are stored. Redis failures never break
answering: the cache is skipped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Protocol

from app.services.retrieval.scope import SearchScope

logger = logging.getLogger(__name__)

KEY_PREFIX = "documind:answers"


class _Redis(Protocol):
    async def lrange(self, name: str, start: int, end: int) -> list[Any]: ...
    def pipeline(self, transaction: bool = ...) -> Any: ...


@dataclass(slots=True)
class CachedAnswer:
    """What is replayed on a hit."""

    question: str
    content: str
    citations: list[dict[str, Any]]
    route: str
    language: str | None
    groundedness_score: float | None
    source_message_id: str
    model: str | None = None
    provider: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class CacheHit:
    """A cached answer and how similar its question was."""

    answer: CachedAnswer
    similarity: float


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity (0 for empty or mismatched vectors)."""
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def namespace(scope: SearchScope, fingerprint: str, language: str | None) -> str:
    """Redis key for answers that are interchangeable for this scope and document set."""

    def iso(value: datetime | None) -> str | None:
        return value.isoformat() if value else None

    parts = {
        "w": str(scope.workspace_id),
        "d": sorted(str(d) for d in scope.document_ids),
        "t": sorted(str(t) for t in scope.file_types),
        "f": iso(scope.uploaded_from),
        "u": iso(scope.uploaded_to),
        "l": language,
        "g": fingerprint,
    }
    digest = hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:32]
    return f"{KEY_PREFIX}:{scope.workspace_id}:{digest}"


class AnswerCache:
    """Look up and store answers by question embedding."""

    def __init__(
        self,
        redis: _Redis | None,
        *,
        similarity: float = 0.95,
        ttl_seconds: int = 86_400,
        max_entries: int = 200,
    ) -> None:
        self._redis = redis
        self._similarity = similarity
        self._ttl = ttl_seconds
        self._max_entries = max_entries

    @property
    def enabled(self) -> bool:
        """False when there is no Redis client."""
        return self._redis is not None

    async def lookup(self, key: str, vector: Sequence[float]) -> CacheHit | None:
        """The most similar stored answer above the threshold, if any."""
        if self._redis is None:
            return None
        try:
            raw_entries = await self._redis.lrange(key, 0, self._max_entries - 1)
        except Exception:
            logger.warning("answer cache read failed", exc_info=True)
            return None
        best: CacheHit | None = None
        for raw in raw_entries:
            try:
                entry = json.loads(raw)
                score = cosine(vector, entry["v"])
                if score >= self._similarity and (best is None or score > best.similarity):
                    best = CacheHit(CachedAnswer(**entry["a"]), score)
            except (ValueError, KeyError, TypeError):
                continue  # an entry from an older format: ignore it
        return best

    async def store(self, key: str, vector: Sequence[float], answer: CachedAnswer) -> None:
        """Remember an answer (newest first, capped, expiring)."""
        if self._redis is None:
            return
        entry = json.dumps(
            {"v": [round(x, 5) for x in vector], "a": asdict(answer)},
            ensure_ascii=False,
            default=str,
        )
        try:
            pipe = self._redis.pipeline(transaction=True)
            pipe.lpush(key, entry)
            pipe.ltrim(key, 0, self._max_entries - 1)
            pipe.expire(key, self._ttl)
            await pipe.execute()
        except Exception:
            logger.warning("answer cache write failed", exc_info=True)


def replay_chunks(text: str, size: int = 48) -> list[str]:
    """Split a cached answer into token-like pieces so it still streams."""
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]
