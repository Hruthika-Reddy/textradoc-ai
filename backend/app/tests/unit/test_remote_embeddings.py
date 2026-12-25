"""Hosted embedding clients: request shape, batching, ordering, normalisation, retries."""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from app.services.embeddings.base import EmbeddingError
from app.services.embeddings.remote import GeminiEmbeddingProvider, OpenAIEmbeddingProvider

Handler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> Callable[[Handler], list[httpx.Request]]:
    """Route the providers' HTTP clients through a handler; returns the request log."""

    def install(handler: Handler) -> list[httpx.Request]:
        seen: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            return handler(request)

        real_client = httpx.AsyncClient

        def client(**kwargs: Any) -> httpx.AsyncClient:
            return real_client(transport=httpx.MockTransport(record), **kwargs)

        monkeypatch.setattr("app.services.embeddings.remote.httpx.AsyncClient", client)
        return seen

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("app.services.embeddings.remote.asyncio.sleep", no_sleep)
    return install


def _norm(vector: list[float]) -> float:
    return math.sqrt(sum(v * v for v in vector))


async def test_gemini_batches_and_normalises(transport: Callable[[Handler], list[Any]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200, json={"embeddings": [{"values": [3.0, 4.0]} for _ in body["requests"]]}
        )

    seen = transport(handler)
    provider = GeminiEmbeddingProvider("key-1", "gemini-embedding-001", dimension=2)
    provider.MAX_BATCH = 2
    vectors = await provider.embed_documents(["a", "b", "c"])

    assert len(vectors) == 3
    assert all(abs(_norm(v) - 1) < 1e-9 for v in vectors)
    assert [len(json.loads(r.content)["requests"]) for r in seen] == [2, 1]
    first = json.loads(seen[0].content)["requests"][0]
    assert first["taskType"] == "RETRIEVAL_DOCUMENT"
    assert first["outputDimensionality"] == 2
    assert seen[0].headers["x-goog-api-key"] == "key-1"
    assert seen[0].url.path.endswith("gemini-embedding-001:batchEmbedContents")

    await provider.embed_query("question")
    assert json.loads(seen[-1].content)["requests"][0]["taskType"] == "RETRIEVAL_QUERY"
    assert provider.name == "gemini:gemini-embedding-001"
    assert await provider.embed_documents([]) == []


async def test_openai_keeps_input_order(transport: Callable[[Handler], list[Any]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        data = [{"index": i, "embedding": [float(i + 1), 0.0]} for i in range(len(body["input"]))]
        return httpx.Response(200, json={"data": list(reversed(data))})

    seen = transport(handler)
    provider = OpenAIEmbeddingProvider("key-2", "text-embedding-3-large", dimension=2)
    vectors = await provider.embed_documents(["x", "y"])

    assert vectors == [[1.0, 0.0], [1.0, 0.0]]
    body = json.loads(seen[0].content)
    assert body == {"model": "text-embedding-3-large", "input": ["x", "y"], "dimensions": 2}
    assert seen[0].headers["authorization"] == "Bearer key-2"
    assert len(await provider.embed_query("q")) == 2


async def test_retries_rate_limits_then_succeeds(transport: Callable[[Handler], list[Any]]) -> None:
    responses = iter(
        [
            httpx.Response(429),
            httpx.Response(503),
            httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}),
        ]
    )
    seen = transport(lambda _request: next(responses))
    vectors = await OpenAIEmbeddingProvider("k", "m", dimension=1).embed_documents(["x"])
    assert vectors == [[1.0]]
    assert len(seen) == 3


async def test_gives_up_after_the_last_attempt(
    transport: Callable[[Handler], list[Any]],
) -> None:
    seen = transport(lambda _request: httpx.Response(500))
    with pytest.raises(EmbeddingError, match="after 4 attempts"):
        await OpenAIEmbeddingProvider("k", "m").embed_query("x")
    assert len(seen) == 4


async def test_client_errors_fail_at_once(transport: Callable[[Handler], list[Any]]) -> None:
    seen = transport(lambda _request: httpx.Response(401, json={"error": "bad key"}))
    with pytest.raises(EmbeddingError, match="HTTP 401"):
        await GeminiEmbeddingProvider("k", "m").embed_query("x")
    assert len(seen) == 1


async def test_network_errors_are_retried(transport: Callable[[Handler], list[Any]]) -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, json={"embeddings": [{"values": [0.0, 2.0]}]})

    transport(handler)
    assert await GeminiEmbeddingProvider("k", "m").embed_query("x") == [0.0, 1.0]


async def test_rate_limits_wait_as_asked_and_keep_trying(
    transport: Callable[[Handler], list[Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []

    async def record_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("app.services.embeddings.remote.asyncio.sleep", record_sleep)
    quota = {"error": {"details": [{"@type": "RetryInfo", "retryDelay": "34s"}]}}
    responses = iter(
        [httpx.Response(429, json=quota)] * 6
        + [httpx.Response(200, json={"embeddings": [{"values": [1.0]}]})]
    )
    seen = transport(lambda _request: next(responses))
    assert await GeminiEmbeddingProvider("k", "m", dimension=1).embed_query("x") == [1.0]
    assert len(seen) == 7  # more than the 4 tries other errors get
    assert all(34 <= w <= 34 * 1.1 for w in waits)


async def test_rate_limits_eventually_give_up(transport: Callable[[Handler], list[Any]]) -> None:
    seen = transport(lambda _request: httpx.Response(429))
    with pytest.raises(EmbeddingError, match="after 10 attempts: HTTP 429"):
        await GeminiEmbeddingProvider("k", "m").embed_query("x")
    assert len(seen) == 10
