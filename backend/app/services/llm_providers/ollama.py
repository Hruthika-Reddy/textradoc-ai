"""Local models through Ollama's ``/api/chat`` (newline-delimited JSON stream)."""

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
from app.services.llm_providers.http import open_stream


class OllamaProvider:
    """No API key; runs wherever ``OLLAMA_BASE_URL`` points."""

    def __init__(
        self, model: str, *, client: httpx.AsyncClient, base_url: str, max_retries: int = 2
    ) -> None:
        self._model = model
        self._client = client
        self._base_url = base_url.rstrip("/")
        self._max_retries = max_retries

    @property
    def name(self) -> str:
        """Provider id."""
        return "ollama"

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
            "stream": True,
            "options": {
                "temperature": options.temperature,
                "num_predict": options.max_output_tokens,
            },
        }
        if options.json_mode:
            payload["format"] = "json"
        usage = Usage(provider=self.name, model=self._model)
        async with open_stream(
            self._client,
            f"{self._base_url}/api/chat",
            payload=payload,
            headers={},
            provider=self.name,
            max_retries=self._max_retries,
        ) as response:
            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise LLMError("ollama: malformed stream chunk") from exc
                if "error" in chunk:
                    raise LLMError(f"ollama: {chunk['error']}")
                text = (chunk.get("message") or {}).get("content")
                if text:
                    yield StreamEvent(text=text)
                if chunk.get("done"):
                    usage.tokens_in = int(chunk.get("prompt_eval_count", 0))
                    usage.tokens_out = int(chunk.get("eval_count", 0))
        yield StreamEvent(usage=usage)

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        """Whole response."""
        return await collect(self.stream(messages, options))
