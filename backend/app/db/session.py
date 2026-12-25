"""Async engine and session factory."""

from __future__ import annotations

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import Settings


class Database:
    """Owns the connection pool for the lifetime of the application."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine
        # expire_on_commit=False: objects stay readable after commit without an
        # implicit (and, under asyncio, forbidden) lazy refresh.
        self.sessionmaker = async_sessionmaker(engine, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings: Settings, *, pooled: bool = True) -> Database:
        """Build an engine from application settings.

        ``pooled=False`` is for Celery tasks, which run each job in a fresh event
        loop: asyncpg connections cannot be reused across loops.
        """
        if not pooled:
            return cls(
                create_async_engine(
                    settings.database_url, echo=settings.db_echo, poolclass=NullPool
                )
            )
        engine = create_async_engine(
            settings.database_url,
            echo=settings.db_echo,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_pre_ping=True,
        )
        return cls(engine)

    def session(self) -> AsyncSession:
        """Open a new session (use as ``async with db.session() as s``)."""
        return self.sessionmaker()

    async def dispose(self) -> None:
        """Close every pooled connection."""
        await self.engine.dispose()
