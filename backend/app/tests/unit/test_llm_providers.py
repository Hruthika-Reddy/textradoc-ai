"""Provider wire formats (mocked HTTP), retries and fallback."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Sequence
from decimal import Decimal

import httpx
import pytest

from app.services.llm_providers.base import (
    ChatMessage,
    Completion,
    GenerationOptions,
    LLMError,
    StreamEvent,
    Usage,
    collect,
    parse_json_object,
)
from app.services.llm_providers.fallback import FallbackLLM, NoProviderAvailableError
from app.services.llm_providers.gemini import GeminiProvider
from app.services.llm_providers.ollama import OllamaProvider
from app.services.llm_providers.openai import OpenAIProvider
from app.services.llm_providers.pricing import estimate_cost

MESSAGES = [ChatMessage("system", "Be brief."), ChatMessage("user", "Hi")]
OPTIONS = GenerationOptions(temperature=0.2, max_output_tokens=50)


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_: float) -> None:
        return None

    monkeypatch.setattr("app.services.llm_providers.http.asyncio.sleep", instant)


def client_for(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def sse(*payloads: object) -> bytes:
    return b"".join(
        f"data: {p if isinstance(p, str) else json.dumps(p)}\n\n".encode() for p in payloads
    )


async def test_gemini_stream_and_payload() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            content=sse(
                {"candidates": [{"content": {"parts": [{"text": "Hel"}]}}]},
                {"candidates": [{"content": {"parts": [{"text": "thinking", "thought": True}]}}]},
                {
                    "candidates": [
                        {"content": {"parts": [{"text": "lo"}]}, "finishReason": "STOP"}
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 7,
                        "candidatesTokenCount": 2,
                        "thoughtsTokenCount": 3,
                    },
                },
            ),
        )

    async with client_for(handler) as client:
        provider = GeminiProvider("k", "gemini-2.5-flash", client=client, thinking_budget=0)
        result = await provider.complete(MESSAGES, GenerationOptions(json_mode=True))

    assert result.text == "Hello"
    assert (result.usage.tokens_in, result.usage.tokens_out) == (7, 5)
    assert "gemini-2.5-flash:streamGenerateContent?alt=sse" in str(seen["url"])
    assert seen["key"] == "k"
    body = seen["body"]
    assert isinstance(body, dict)
    assert body["systemInstruction"] == {"parts": [{"text": "Be brief."}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Hi"}]}]
    assert body["generationConfig"]["responseMimeType"] == "application/json"
    assert body["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 0}


async def test_gemini_blocked_response_is_an_error() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sse({"candidates": [{"finishReason": "SAFETY"}]}))

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match="blocked"):
            await GeminiProvider("k", "m", client=client).complete(MESSAGES, OPTIONS)


async def test_openai_stream_with_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
        assert request.headers["authorization"] == "Bearer sk"
        return httpx.Response(
            200,
            content=sse(
                {"choices": [{"delta": {"content": "Hi "}}]},
                {"choices": [{"delta": {"content": "there"}}]},
                {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": 2}},
                "[DONE]",
            ),
        )

    async with client_for(handler) as client:
        result = await OpenAIProvider("sk", "gpt-4o-mini", client=client).complete(
            MESSAGES, OPTIONS
        )
    assert result.text == "Hi there"
    assert (result.usage.provider, result.usage.tokens_in, result.usage.tokens_out) == (
        "openai",
        9,
        2,
    )


async def test_ollama_ndjson_stream() -> None:
    lines = [
        {"message": {"content": "Na"}, "done": False},
        {"message": {"content": "maste"}, "done": False},
        {"message": {"content": ""}, "done": True, "prompt_eval_count": 4, "eval_count": 3},
    ]

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines).encode())

    async with client_for(handler) as client:
        provider = OllamaProvider("llama3.1:8b", client=client, base_url="http://ollama:11434")
        result = await provider.complete(MESSAGES, OPTIONS)
    assert result.text == "Namaste"
    assert (result.usage.tokens_in, result.usage.tokens_out) == (4, 3)


async def test_retries_rate_limits_then_succeeds() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(429, json={"error": "slow down"})
        return httpx.Response(
            200, content=sse({"choices": [{"delta": {"content": "ok"}}]}, "[DONE]")
        )

    async with client_for(handler) as client:
        result = await OpenAIProvider("sk", "m", client=client, max_retries=3).complete(
            MESSAGES, OPTIONS
        )
    assert result.text == "ok"
    assert len(attempts) == 3


async def test_client_errors_are_not_retried() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(400, json={"error": "bad model"})

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match="HTTP 400"):
            await OpenAIProvider("sk", "m", client=client).complete(MESSAGES, OPTIONS)
    assert len(attempts) == 1


class StubProvider:
    def __init__(self, name: str, *, fail_after: int | None = None, fail: bool = False) -> None:
        self.name, self.model = name, f"{name}-model"
        self.fail, self.fail_after = fail, fail_after

    async def stream(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> AsyncIterator[StreamEvent]:
        if self.fail:
            raise LLMError(f"{self.name} down")
        for i, word in enumerate(["one ", "two"]):
            if self.fail_after is not None and i == self.fail_after:
                raise LLMError("connection lost")
            yield StreamEvent(text=word)
        yield StreamEvent(usage=Usage(self.name, self.model, 1, 2))

    async def complete(
        self, messages: Sequence[ChatMessage], options: GenerationOptions
    ) -> Completion:
        return await collect(self.stream(messages, options))


async def test_fallback_switches_before_first_token() -> None:
    llm = FallbackLLM([StubProvider("gemini", fail=True), StubProvider("openai")])
    result = await llm.complete(MESSAGES, OPTIONS)
    assert result.text == "one two"
    assert result.usage.provider == "openai"
    assert result.usage.fallback_used is True
    assert llm.name == "gemini>openai"


async def test_no_fallback_after_text_was_streamed() -> None:
    llm = FallbackLLM([StubProvider("gemini", fail_after=1), StubProvider("openai")])
    with pytest.raises(LLMError, match="connection lost"):
        await collect(llm.stream(MESSAGES, OPTIONS))


async def test_whole_responses_fall_back_even_after_partial_text() -> None:
    # Nothing has been shown yet, so the half-finished response is simply discarded.
    llm = FallbackLLM([StubProvider("gemini", fail_after=1), StubProvider("openai")])
    result = await llm.complete(MESSAGES, OPTIONS)
    assert result.text == "one two"
    assert result.usage.provider == "openai"
    assert result.usage.fallback_used


async def test_all_providers_down() -> None:
    with pytest.raises(NoProviderAvailableError, match="gemini down"):
        await FallbackLLM([StubProvider("gemini", fail=True)]).complete(MESSAGES, OPTIONS)
    with pytest.raises(NoProviderAvailableError, match="None is configured"):
        await FallbackLLM([]).complete(MESSAGES, OPTIONS)


def test_parse_json_object_tolerates_fences() -> None:
    assert parse_json_object('{"a": 1}') == {"a": 1}
    assert parse_json_object('```json\n{"a": [1, 2]}\n```') == {"a": [1, 2]}
    assert parse_json_object('Sure! {"q": "x"} hope that helps') == {"q": "x"}
    with pytest.raises(ValueError, match="JSON"):
        parse_json_object("no json")
    with pytest.raises(ValueError, match="object"):
        parse_json_object("[1, 2]")


def test_cost_estimates() -> None:
    assert estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000) == Decimal("0.750000")
    assert estimate_cost("llama3.1:8b", 5000, 5000) == Decimal(0)


OVERLOADED = {
    "error": {"code": 503, "message": "The model is overloaded.", "status": "UNAVAILABLE"}
}


async def test_gemini_retries_an_overloaded_error_sent_inside_the_stream() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) < 3:
            return httpx.Response(200, content=sse(OVERLOADED))
        return httpx.Response(
            200, content=sse({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        )

    async with client_for(handler) as client:
        result = await GeminiProvider("k", "m", client=client, max_retries=3).complete(
            MESSAGES, OPTIONS
        )
    assert result.text == "ok"
    assert len(attempts) == 3


async def test_gemini_gives_up_after_the_last_attempt() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(200, content=sse(OVERLOADED))

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match=r"overloaded.*3 attempts") as caught:
            await GeminiProvider("k", "m", client=client, max_retries=3).complete(MESSAGES, OPTIONS)
    assert caught.value.retryable
    assert len(attempts) == 3


async def test_gemini_does_not_restart_an_answer_that_already_began() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(
            200,
            content=sse({"candidates": [{"content": {"parts": [{"text": "Hel"}]}}]}, OVERLOADED),
        )

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match="after the answer had started"):
            await collect(GeminiProvider("k", "m", client=client).stream(MESSAGES, OPTIONS))
    assert len(attempts) == 1


async def test_gemini_whole_response_restarts_after_partial_text() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        if len(attempts) == 1:
            return httpx.Response(
                200,
                content=sse({"candidates": [{"content": {"parts": [{"text": "[{"}]}}]}, OVERLOADED),
            )
        return httpx.Response(
            200, content=sse({"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})
        )

    async with client_for(handler) as client:
        result = await GeminiProvider("k", "m", client=client).complete(MESSAGES, OPTIONS)
    assert result.text == "ok"  # the partial "[{" from the failed attempt is discarded
    assert len(attempts) == 2


async def test_gemini_permanent_stream_errors_are_not_retried() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(
            200,
            content=sse({"error": {"code": 400, "message": "bad", "status": "INVALID_ARGUMENT"}}),
        )

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match="bad"):
            await GeminiProvider("k", "m", client=client).complete(MESSAGES, OPTIONS)
    assert len(attempts) == 1


async def test_out_of_credit_is_not_retried() -> None:
    attempts: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        attempts.append(1)
        return httpx.Response(429, json={"error": {"code": "insufficient_quota"}})

    async with client_for(handler) as client:
        with pytest.raises(LLMError, match="HTTP 429"):
            await OpenAIProvider("sk", "m", client=client, max_retries=3).complete(
                MESSAGES, OPTIONS
            )
    assert len(attempts) == 1
