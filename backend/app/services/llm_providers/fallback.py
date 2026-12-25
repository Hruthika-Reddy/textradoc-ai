"""Automatic provider fallback."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Sequence

from app.services.llm_providers.base import (
    ChatMessage,
    Completion,
    GenerationOptions,
    LLMError,
    LLMProvider,
    StreamEvent,
)

logger = logging.getLogger(__name__)


class NoProviderAvailableError(LLMError):
    """Every provider failed (or none is configured)."""


class FallbackLLM:
    """Tries each provider in order until one succeeds.

    A provider may only be swapped *before* it has produced text: once tokens
    reach the user, switching models mid-answer would garble the response, so a
    failure after the first token is raised instead.
    """

    def __init__(self, providers: Sequence[LLMProvider]) -> None:
        self._providers = list(providers)

    @property
    def providers(self) -> list[LLMProvider]:
        """The chain, primary first."""
        return list(self._providers)

    @property
    def name(self) -> str:
        """Names of the chain, e.g. ``gemini>openai``."""
        return ">".join(p.name for p in self._providers) or "none"

    @property
    def model(self) -> str:
        """The primary model."""
        return self._providers[0].model if self._providers else ""

    async def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        """Stream from the first provider that works; usage marks fallbacks."""
        errors: list[str] = []
        for index, provider in enumerate(self._providers):
            started = False
            try:
                async for event in provider.stream(messages, options):
                    if event.usage is not None:
                        event.usage.fallback_used = index > 0
                    elif event.text:
                        started = True
                    yield event
                return
            except LLMError as exc:
                if started:
                    raise
                errors.append(str(exc))
                logger.warning(
                    "llm provider failed; trying the next one",
                    extra={"provider": provider.name, "error": str(exc)},
                )
        raise NoProviderAvailableError(
            "No language model is available. " + ("; ".join(errors) or "None is configured.")
        )

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        """Whole response from the first provider that works.

        Nothing is shown until the response is complete, so a provider that fails
        part-way can still be swapped for the next one.
        """
        errors: list[str] = []
        for index, provider in enumerate(self._providers):
            try:
                result = await provider.complete(messages, options)
            except LLMError as exc:
                errors.append(str(exc))
                logger.warning(
                    "llm provider failed; trying the next one",
                    extra={"provider": provider.name, "error": str(exc)},
                )
                continue
            result.usage.fallback_used = index > 0
            return result
        raise NoProviderAvailableError(
            "No language model is available. " + ("; ".join(errors) or "None is configured.")
        )
