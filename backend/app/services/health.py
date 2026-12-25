"""Dependency checks for the readiness probe."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from typing import Literal

from redis.asyncio import Redis
from sqlalchemy import text

from app.db.session import Database

logger = logging.getLogger(__name__)

CHECK_TIMEOUT_SECONDS = 2.0

CheckResult = Literal["ok", "error"]


class HealthService:
    """Pings each backing service with a short timeout."""

    def __init__(self, db: Database, redis: Redis) -> None:
        self._db = db
        self._redis = redis

    async def readiness(self) -> dict[str, CheckResult]:
        """Run all checks concurrently. Returns ``{"database": "ok", "redis": "error"}``."""
        names = ("database", "redis")
        results = await asyncio.gather(self._run(self._check_db), self._run(self._check_redis))
        return dict(zip(names, results, strict=True))

    async def _run(self, check: Callable[[], Awaitable[None]]) -> CheckResult:
        try:
            async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
                await check()
        except Exception:
            logger.warning("readiness check failed", extra={"check": check.__name__}, exc_info=True)
            return "error"
        return "ok"

    async def _check_db(self) -> None:
        async with self._db.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))

    async def _check_redis(self) -> None:
        await self._redis.ping()
