"""The demo seed: real Postgres, real services and ingestion pipeline, fake models."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from sqlalchemy import text, update

from app.db.base import Base
from app.db.models import Document, DocumentStatus
from app.main import create_app
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.email import LoggingEmailSender
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.seed import DemoSeeder, SeedOptions
from app.services.storage import LocalStorage
from app.services.tokenization import ApproximateTokenizer
from app.tests.conftest import make_settings
from app.tests.fakes import BagOfWordsEmbedder, InlineQueue, InMemoryBroker
from app.tests.integration.conftest import make_client

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")

PASSWORD = "Seed-password-123"


@pytest.fixture
async def app(migrated_database_url: str) -> AsyncIterator[FastAPI]:
    application = create_app(make_settings(database_url=migrated_database_url))
    async with application.router.lifespan_context(application):
        yield application
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        async with application.state.db.engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


@pytest.fixture
def queue() -> InlineQueue:
    return InlineQueue()


@pytest.fixture
def seeder(app: FastAPI, queue: InlineQueue, tmp_path: Path) -> DemoSeeder:
    storage, broker = LocalStorage(tmp_path), InMemoryBroker()
    queue.pipeline = IngestionPipeline(
        database=app.state.db,
        storage=storage,
        embedder=BagOfWordsEmbedder(),
        broker=broker,
        chunker=StructureAwareChunker(ApproximateTokenizer(), ChunkingConfig(chunk_size=80)),
        ocr=None,
    )

    async def drain_instead_of_sleeping(_seconds: float) -> None:
        await queue.drain()

    return DemoSeeder(
        app.state.db.session,
        app.state.settings,
        storage=storage,
        ingestion_queue=queue,
        broker=broker,
        email_sender=LoggingEmailSender(reveal_links=False),
        sleep=drain_instead_of_sleeping,
        poll_seconds=0,
    )


async def test_seed_is_resumable_and_idempotent(
    app: FastAPI, seeder: DemoSeeder, queue: InlineQueue
) -> None:
    # 1st run without waiting: account, workspace and queued documents.
    first = await seeder.run(SeedOptions(wait_seconds=0))
    assert first.account_created
    assert first.generated_password
    assert set(first.documents) == {
        "biology-the-cell.md",
        "history-french-revolution.md",
        "physics-laws-of-motion.md",
    }
    assert all(s is DocumentStatus.QUEUED for s in first.documents.values())
    assert any("still processing" in note for note in first.notes)
    assert len(queue.pending) == 3

    # The worker processes them; the 2nd run reuses everything.
    await queue.drain()
    second = await seeder.run(SeedOptions(wait_seconds=0, password=PASSWORD))
    assert not second.account_created
    assert second.generated_password is None
    assert any("password was not changed" in note for note in second.notes)
    assert second.workspace_id == first.workspace_id
    assert all(s is DocumentStatus.READY for s in second.documents.values())
    assert queue.pending == []  # nothing re-uploaded

    # A 3rd run changes nothing.
    third = await seeder.run(SeedOptions(wait_seconds=0))
    assert third.workspace_id == second.workspace_id
    assert queue.pending == []

    # The generated password signs in through the API.
    async with make_client(app) as client:
        login = await client.post(
            "/api/v1/auth/login",
            json={"email": "demo@example.com", "password": first.generated_password},
        )
        assert login.status_code == 200, login.text


async def test_seed_waits_for_ingestion(app: FastAPI, seeder: DemoSeeder) -> None:
    report = await seeder.run(
        SeedOptions(email="Owner@Example.com", password=PASSWORD, wait_seconds=60)
    )
    assert report.email == "owner@example.com"
    assert report.generated_password is None
    assert all(s is DocumentStatus.READY for s in report.documents.values())
    assert report.workspace_url.endswith(f"/w/{report.workspace_id}/dashboard")

    # The new account has one workspace: its personal one, now holding the demo.
    async with make_client(app) as client:
        await client.post(
            "/api/v1/auth/login", json={"email": "owner@example.com", "password": PASSWORD}
        )
        workspaces = (await client.get("/api/v1/workspaces")).json()
        assert [(w["id"], w["name"]) for w in workspaces] == [
            (str(report.workspace_id), "Demo workspace")
        ]


async def test_seed_requeues_failed_documents(
    app: FastAPI, seeder: DemoSeeder, queue: InlineQueue
) -> None:
    await seeder.run(SeedOptions(wait_seconds=0, password=PASSWORD))
    await queue.drain()
    async with app.state.db.session() as session:
        await session.execute(
            update(Document)
            .where(Document.original_filename == "physics-laws-of-motion.md")
            .values(status=DocumentStatus.FAILED, error_message="boom")
        )
        await session.commit()

    report = await seeder.run(SeedOptions(wait_seconds=0))
    assert report.documents["physics-laws-of-motion.md"] is DocumentStatus.QUEUED
    assert len(queue.pending) == 1


async def test_seed_rejects_a_weak_password(seeder: DemoSeeder) -> None:
    with pytest.raises(ValueError, match="letter and a digit"):
        await seeder.run(SeedOptions(password="short"))
