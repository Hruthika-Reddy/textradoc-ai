"""HTTP plumbing shared by the providers: retries before the stream starts."""

from __future__ import annotations

import asyncio
import logging
import random
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.services.llm_providers.base import (
    Completion,
    LLMError,
    StreamEvent,
    TransientStreamError,
    collect,
)

logger = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({408, 409, 429, 500, 502, 503, 504})
# A 429 that means "out of credit/quota", not "slow down": waiting will not help.
_NO_CREDIT = ("insufficient_quota", "credit_balance", "billing_hard_limit")


def backoff_delay(attempt: int, base_delay: float) -> float:
    """Exponential backoff with jitter: ~1 s, 2 s, 4 s ..."""
    return float(base_delay * 2 ** (attempt - 1) * (1 + random.random() / 2))  # noqa: S311


@asynccontextmanager
async def open_stream(
    client: httpx.AsyncClient,
    url: str,
    *,
    payload: dict[str, Any],
    headers: dict[str, str],
    provider: str,
    max_retries: int,
    base_delay: float = 1.0,
) -> AsyncIterator[httpx.Response]:
    """POST and yield the streaming response once it returns 2xx.

    Rate limits, 5xx and network errors are retried with exponential backoff and
    jitter. Retries only happen *before* any output is consumed, so a retry never
    duplicates text.

    Raises:
        LLMError: after the last attempt, or at once for non-retryable errors.
    """
    for attempt in range(1, max_retries + 1):
        reason: str
        streaming = False
        try:
            async with client.stream("POST", url, json=payload, headers=headers) as response:
                if response.status_code < 400:
                    streaming = True
                    yield response
                    return
                body = (await response.aread())[:500].decode(errors="replace")
                if response.status_code not in RETRYABLE_STATUS or any(
                    marker in body for marker in _NO_CREDIT
                ):
                    raise LLMError(f"{provider}: HTTP {response.status_code}: {body}")
                reason = f"HTTP {response.status_code}"
        except httpx.TransportError as exc:  # includes timeouts
            if streaming:  # output was already consumed: never retry mid-stream
                raise LLMError(f"{provider}: stream interrupted ({type(exc).__name__})") from exc
            reason = "timeout" if isinstance(exc, httpx.TimeoutException) else type(exc).__name__
        if attempt == max_retries:
            raise LLMError(
                f"{provider}: failed after {max_retries} attempts ({reason})", retryable=True
            )
        delay = backoff_delay(attempt, base_delay)
        logger.warning(
            "llm retry", extra={"provider": provider, "reason": reason, "delay_s": delay}
        )
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


async def retry_stream(
    make_stream: Callable[[], AsyncIterator[StreamEvent]],
    *,
    provider: str,
    max_retries: int,
    base_delay: float = 1.0,
) -> AsyncIterator[StreamEvent]:
    """Run a stream again when it reports a temporary error before any text.

    ``open_stream`` covers failures of the HTTP response itself; this covers the
    provider failing *inside* a 200 stream. Once text has been passed on, a failure is
    raised as is: starting over would repeat the words the user already saw.
    """
    for attempt in range(1, max_retries + 1):
        started = False
        try:
            async for event in make_stream():
                started = started or bool(event.text)
                yield event
            return
        except TransientStreamError as exc:
            if started:
                raise LLMError(f"{exc} (after the answer had started)") from exc
            if attempt == max_retries:
                raise LLMError(
                    f"{exc} (still failing after {max_retries} attempts)", retryable=True
                ) from exc
            delay = backoff_delay(attempt, base_delay)
            logger.warning(
                "llm retry",
                extra={"provider": provider, "reason": str(exc), "delay_s": delay},
            )
            await asyncio.sleep(delay)


async def retry_collect(
    make_stream: Callable[[], AsyncIterator[StreamEvent]],
    *,
    provider: str,
    max_retries: int,
    base_delay: float = 2.0,
) -> Completion:
    """Collect a whole response, starting over on a temporary in-stream error.

    Unlike :func:`retry_stream` this may restart after text has arrived: nothing has
    been shown to anyone yet, so a partial response is simply thrown away.
    """
    for attempt in range(1, max_retries + 1):
        try:
            return await collect(make_stream())
        except TransientStreamError as exc:
            if attempt == max_retries:
                raise LLMError(
                    f"{exc} (still failing after {max_retries} attempts)", retryable=True
                ) from exc
            delay = backoff_delay(attempt, base_delay)
            logger.warning(
                "llm retry",
                extra={"provider": provider, "reason": str(exc), "delay_s": delay},
            )
            await asyncio.sleep(delay)
    raise AssertionError("unreachable")


async def sse_data(response: httpx.Response) -> AsyncIterator[str]:
    """The ``data:`` payloads of a Server-Sent Events response."""
    async for line in response.aiter_lines():
        if line.startswith("data:"):
            yield line[5:].strip()
