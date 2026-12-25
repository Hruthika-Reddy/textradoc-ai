"""The LLM provider interface shared by every backend."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """One message of a prompt."""

    role: Role
    content: str


@dataclass(slots=True)
class Usage:
    """Token counts for one call, and which provider/model served it."""

    provider: str = ""
    model: str = ""
    tokens_in: int = 0
    tokens_out: int = 0
    fallback_used: bool = False


@dataclass(slots=True)
class Completion:
    """A finished (non-streamed) completion."""

    text: str
    usage: Usage


@dataclass(slots=True)
class StreamEvent:
    """A streamed piece: either text, or the final usage (``text`` empty)."""

    text: str = ""
    usage: Usage | None = None


@dataclass(frozen=True, slots=True)
class GenerationOptions:
    """Sampling options."""

    temperature: float = 0.1
    max_output_tokens: int = 1500
    json_mode: bool = False
    extra: dict[str, Any] = field(default_factory=dict)


class LLMError(Exception):
    """A provider call failed.

    ``retryable`` marks transient problems (rate limits, 5xx, timeouts); the
    fallback chain moves to the next provider for any error.
    """

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class TransientStreamError(LLMError):
    """The provider accepted the request (HTTP 200) and then reported a temporary
    problem inside the stream, e.g. Gemini's 503 "model is overloaded". Safe to retry
    as long as no text has been passed on yet."""

    def __init__(self, message: str) -> None:
        super().__init__(message, retryable=True)


class LLMProvider(Protocol):
    """A chat model."""

    @property
    def name(self) -> str:
        """Provider id: ``gemini``, ``openai`` or ``ollama``."""

    @property
    def model(self) -> str:
        """Model id sent to the provider."""

    def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        """Yield text pieces, then one event carrying the usage."""

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        """Whole response at once."""


async def collect(stream: AsyncIterator[StreamEvent]) -> Completion:
    """Drain a stream into a :class:`Completion`."""
    parts: list[str] = []
    usage = Usage()
    async for event in stream:
        if event.text:
            parts.append(event.text)
        if event.usage is not None:
            usage = event.usage
    return Completion("".join(parts), usage)


_JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating code fences and chatter.

    Raises:
        ValueError: no JSON object could be parsed.
    """
    cleaned = text.strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        match = _JSON_OBJECT.search(cleaned)
        if match is None:
            raise ValueError("no JSON object in model output") from None
        try:
            value = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError("invalid JSON in model output") from exc
    if not isinstance(value, dict):
        raise ValueError("model output is not a JSON object")
    return value
