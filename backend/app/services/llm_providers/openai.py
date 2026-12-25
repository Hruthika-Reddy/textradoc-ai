"""OpenAI Chat Completions (also works with OpenAI-compatible servers)."""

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
    Usage,
    collect,
)
from app.services.llm_providers.http import open_stream, sse_data


class OpenAIProvider:
    """``POST {base_url}/chat/completions`` with ``stream: true``."""

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        client: httpx.AsyncClient,
        base_url: str = "https://api.openai.com/v1",
        max_retries: int = 3,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._max_retries = max_retries

    @property
    def name(self) -> str:
        """Provider id."""
        return "openai"

    @property
    def model(self) -> str:
        """Model id."""
        return self._model

    async def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        """Stream text, then usage."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": options.temperature,
            "max_tokens": options.max_output_tokens,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if options.json_mode:
            payload["response_format"] = {"type": "json_object"}
        usage = Usage(provider=self.name, model=self._model)
        async with open_stream(
            self._client,
            f"{self._base_url}/chat/completions",
            payload=payload,
            headers={"Authorization": f"Bearer {self._api_key}"},
            provider=self.name,
            max_retries=self._max_retries,
        ) as response:
            async for data in sse_data(response):
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError as exc:
                    raise LLMError("openai: malformed stream chunk") from exc
                if "error" in chunk:
                    raise LLMError(f"openai: {chunk['error'].get('message', 'error')}")
                for choice in chunk.get("choices", [])[:1]:
                    text = (choice.get("delta") or {}).get("content")
                    if text:
                        yield StreamEvent(text=text)
                if chunk.get("usage"):
                    usage.tokens_in = int(chunk["usage"].get("prompt_tokens", 0))
                    usage.tokens_out = int(chunk["usage"].get("completion_tokens", 0))
        yield StreamEvent(usage=usage)

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        """Whole response."""
        return await collect(self.stream(messages, options))
