"""Per-user (or per-IP) rate limiting over Redis fixed windows.

Each request increments ``documind:rl:<bucket>:<subject>:<window>``; the key expires
with its window. Fixed windows can let up to 2x the limit through across a window
boundary, which is fine for abuse protection and costs a single round trip.

If Redis is unreachable the request is allowed (fail open): an outage of the cache
must not take the whole API down.
"""

from __future__ import annotations

import logging
import math
import time
from typing import Protocol

from app.core.errors import RateLimitedError
from app.core.rates import Rate

logger = logging.getLogger(__name__)


class _Pipeline(Protocol):
    def incr(self, name: str) -> object: ...
    def expire(self, name: str, time: int) -> object: ...
    async def execute(self) -> list[object]: ...


class _Redis(Protocol):
    def pipeline(self, transaction: bool = ...) -> _Pipeline: ...


class RateLimiter:
    """Counts requests per bucket and subject; raises when a window is full."""

    def __init__(self, redis: _Redis | None, *, enabled: bool = True) -> None:
        self._redis = redis
        self._enabled = enabled and redis is not None

    async def hit(self, bucket: str, subject: str, rate: Rate, *, now: float | None = None) -> int:
        """Count one request; return how many remain in this window.

        Raises:
            RateLimitedError: the window's limit is already used up.
        """
        if not self._enabled or self._redis is None:
            return rate.limit
        now = time.time() if now is None else now
        window = int(now // rate.window_seconds)
        key = f"documind:rl:{bucket}:{subject}:{window}"
        try:
            pipe = self._redis.pipeline(transaction=True)
            pipe.incr(key)
            pipe.expire(key, rate.window_seconds + 1)
            count = int(str((await pipe.execute())[0]))
        except Exception:
            logger.warning("rate limiter unavailable; allowing request", exc_info=True)
            return rate.limit
        if count > rate.limit:
            retry_after = max(1, math.ceil((window + 1) * rate.window_seconds - now))
            logger.info(
                "rate limited", extra={"bucket": bucket, "subject": subject, "limit": rate.limit}
            )
            raise RateLimitedError(
                f"Too many requests. Try again in {_human(retry_after)}.", retry_after=retry_after
            )
        return rate.limit - count


def _human(seconds: int) -> str:
    if seconds < 90:
        return f"{seconds} seconds"
    if seconds < 5400:
        return f"{math.ceil(seconds / 60)} minutes"
    return f"{math.ceil(seconds / 3600)} hours"
