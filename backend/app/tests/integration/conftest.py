"""Integration fixtures: a real, migrated Postgres + pgvector database.

The database comes from ``TEST_DATABASE_URL`` when set (CI service container),
otherwise from a throwaway testcontainers ``pgvector/pgvector:pg16`` container.
Without either, these tests are skipped.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.api.deps import get_email_sender
from app.core.config import normalize_database_url
from app.db.base import Base
from app.main import create_app
from app.tests.conftest import make_settings

BACKEND_DIR = Path(__file__).resolve().parents[3]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Mark everything in this package so ``-m "not integration"`` skips it."""
    for item in items:
        if "integration" in item.nodeid:
            item.add_marker(pytest.mark.integration)


class RecordingEmailSender:
    """Captures outgoing email instead of sending it."""

    def __init__(self) -> None:
        self.password_resets: list[tuple[str, str]] = []
        self.invitations: list[tuple[str, str]] = []
        self.added: list[tuple[str, str]] = []
        self.delivers = True

    async def send_password_reset(self, *, to: str, reset_url: str) -> None:
        self.password_resets.append((to, reset_url))

    async def send_invitation(
        self, *, to: str, workspace_name: str, inviter_name: str, invite_url: str
    ) -> bool:
        self.invitations.append((to, invite_url))
        return self.delivers

    async def send_added_to_workspace(
        self, *, to: str, workspace_name: str, inviter_name: str, workspace_url: str
    ) -> bool:
        self.added.append((to, workspace_url))
        return self.delivers


@pytest.fixture(scope="session")
def database_url() -> Iterator[str]:
    explicit = os.getenv("TEST_DATABASE_URL")
    if explicit:
        yield normalize_database_url(explicit)
        return
    try:
        from testcontainers.postgres import PostgresContainer

        container = PostgresContainer("pgvector/pgvector:pg16", driver="asyncpg")
        container.start()
    except Exception as exc:
        pytest.skip(f"no TEST_DATABASE_URL and Docker is unavailable: {exc}")
    try:
        yield container.get_connection_url()
    finally:
        container.stop()


async def _reset_schema(database_url: str) -> None:
    """Start from an empty database (some revisions are one-way, so no downgrade)."""
    engine = create_async_engine(normalize_database_url(database_url))
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()


@pytest.fixture(scope="session")
def migrated_database_url(database_url: str) -> str:
    """Run the real Alembic migrations (not ``create_all``) so they are tested too."""
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "app" / "db" / "migrations"))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    asyncio.run(_reset_schema(database_url))
    command.upgrade(config, "head")
    return database_url


@pytest.fixture
def outbox() -> RecordingEmailSender:
    return RecordingEmailSender()


@pytest.fixture
async def app(migrated_database_url: str, outbox: RecordingEmailSender) -> AsyncIterator[FastAPI]:
    application = create_app(make_settings(database_url=migrated_database_url))
    application.dependency_overrides[get_email_sender] = lambda: outbox
    async with application.router.lifespan_context(application):
        yield application
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        async with application.state.db.engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


def make_client(app: FastAPI, cookies: dict[str, str] | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver", cookies=cookies
    )


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    async with make_client(app) as c:
        yield c
