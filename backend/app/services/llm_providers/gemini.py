"""Google Gemini over the Generative Language REST API."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from app.services.llm_providers.base import (
    ChatMessage,
    Completion,
    GenerationOptions,
    LLMError,
    StreamEvent,
    TransientStreamError,
    Usage,
)
from app.services.llm_providers.http import (
    RETRYABLE_STATUS,
    open_stream,
    retry_collect,
    retry_stream,
    sse_data,
)

# Error statuses Gemini sends inside a stream that clear up on their own.
_TRANSIENT = frozenset({"UNAVAILABLE", "INTERNAL", "DEADLINE_EXCEEDED", "RESOURCE_EXHAUSTED"})


class GeminiProvider:
    """``models/{model}:streamGenerateContent?alt=sse``."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        client: httpx.AsyncClient,
        max_retries: int = 3,
        thinking_budget: int | None = None,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client
        self._max_retries = max_retries
        self._thinking_budget = thinking_budget

    @property
    def name(self) -> str:
        """Provider id."""
        return "gemini"

    @property
    def model(self) -> str:
        """Model id."""
        return self._model

    def _payload(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> dict[str, Any]:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]
        config: dict[str, Any] = {
            "temperature": options.temperature,
            "maxOutputTokens": options.max_output_tokens,
        }
        if options.json_mode:
            config["responseMimeType"] = "application/json"
        if self._thinking_budget is not None:
            config["thinkingConfig"] = {"thinkingBudget": self._thinking_budget}
        payload: dict[str, Any] = {"contents": contents, "generationConfig": config}
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        return payload

    def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        """Stream text, then usage; retried if Gemini is briefly overloaded."""
        return retry_stream(
            lambda: self._stream_once(messages, options),
            provider=self.name,
            max_retries=self._max_retries,
        )

    async def _stream_once(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        url = f"{self.BASE_URL}/models/{self._model}:streamGenerateContent?alt=sse"
        usage = Usage(provider=self.name, model=self._model)
        async with open_stream(
            self._client,
            url,
            payload=self._payload(messages, options),
            headers={"x-goog-api-key": self._api_key},
            provider=self.name,
            max_retries=self._max_retries,
        ) as response:
            async for data in sse_data(response):
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise LLMError("gemini: malformed stream chunk") from exc
                if "error" in chunk:
                    error = chunk["error"]
                    message = f"gemini: {error.get('message', 'error')}"
                    if error.get("code") in RETRYABLE_STATUS or error.get("status") in _TRANSIENT:
                        raise TransientStreamError(message)
                    raise LLMError(message)
                for candidate in chunk.get("candidates", [])[:1]:
                    for part in candidate.get("content", {}).get("parts", []):
                        if part.get("text") and not part.get("thought"):
                            yield StreamEvent(text=part["text"])
                    if candidate.get("finishReason") in {
                        "SAFETY",
                        "RECITATION",
                        "PROHIBITED_CONTENT",
                    }:
                        raise LLMError(f"gemini: response blocked ({candidate['finishReason']})")
                meta = chunk.get("usageMetadata")
                if meta:
                    usage.tokens_in = int(meta.get("promptTokenCount", 0))
                    usage.tokens_out = int(meta.get("candidatesTokenCount", 0)) + int(
                        meta.get("thoughtsTokenCount", 0)
                    )
        yield StreamEvent(usage=usage)

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        """Whole response; restarted from scratch if Gemini is briefly overloaded,
        even part-way through, since nothing has been shown yet."""
        return await retry_collect(
            lambda: self._stream_once(messages, options),
            provider=self.name,
            max_retries=self._max_retries,
        )
