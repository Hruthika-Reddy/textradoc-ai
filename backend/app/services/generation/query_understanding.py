"""Query rewriting, multi-query expansion and related-question suggestions.

All three are best-effort: if the LLM fails, the pipeline continues with the
original question (and simply no expansions or suggestions).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence

from app.services.generation.prompts import expand_messages, rewrite_messages, suggest_messages
from app.services.generation.usage import UsageMeter
from app.services.llm_providers.base import (
    ChatMessage,
    GenerationOptions,
    LLMError,
    LLMProvider,
    parse_json_object,
)

logger = logging.getLogger(__name__)

_JSON = GenerationOptions(temperature=0.0, max_output_tokens=400, json_mode=True)


class QueryUnderstanding:
    """Small LLM calls around retrieval."""

    def __init__(self, llm: LLMProvider, meter: UsageMeter) -> None:
        self._llm = llm
        self._meter = meter

    async def _json(self, messages: list[ChatMessage], key: str) -> object | None:
        try:
            completion = await self._llm.complete(messages, _JSON)
        except LLMError:
            logger.warning("query-understanding call failed", extra={"step": key}, exc_info=True)
            return None
        self._meter.add(completion.usage)
        try:
            return parse_json_object(completion.text).get(key)
        except ValueError:
            logger.warning("query-understanding returned invalid JSON", extra={"step": key})
            return None

    async def rewrite(self, question: str, history: Sequence[ChatMessage]) -> str:
        """Standalone version of a follow-up question (unchanged without history)."""
        if not history:
            return question
        value = await self._json(rewrite_messages(question, history), "question")
        if isinstance(value, str) and value.strip():
            return value.strip()[:2000]
        return question

    async def expand(self, question: str, n: int = 3) -> list[str]:
        """Up to ``n`` alternative search queries."""
        value = await self._json(expand_messages(question, n), "queries")
        if not isinstance(value, list):
            return []
        return [q.strip()[:500] for q in value if isinstance(q, str) and q.strip()][:n]

    async def suggest(self, question: str, excerpts: Sequence[str]) -> list[str]:
        """Related questions the documents can answer."""
        if not excerpts:
            return []
        value = await self._json(suggest_messages(question, excerpts), "questions")
        if not isinstance(value, list):
            return []
        return [q.strip()[:300] for q in value if isinstance(q, str) and q.strip()][:3]
