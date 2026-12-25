"""Document upload -> ingestion -> library, end to end.

The Celery queue is replaced by an in-process queue that runs the real pipeline when
drained; embeddings come from a deterministic fake so no model download is needed.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import uuid
from collections.abc import AsyncIterator, Sequence
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.api.deps import get_email_sender, get_progress_broker
from app.db.models import (
    Chunk,
    ChunkLevel,
    ChunkType,
    Document,
    DocumentPage,
    DocumentStatus,
    User,
    WorkspaceMember,
    WorkspaceRole,
)
from app.db.models.document import EMBEDDING_DIM
from app.main import create_app
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.progress import ProgressEvent
from app.services.storage import LocalStorage
from app.services.tokenization import ApproximateTokenizer
from app.tests.conftest import make_settings
from app.tests.integration.conftest import RecordingEmailSender, make_client

PASSWORD = "analytical-engine-1843"

HANDBOOK = b"""# Employee Handbook

Welcome to the company. This handbook explains our policies.

## Leave policy

Employees receive twenty days of paid leave per year. Unused leave carries over.

Table 1: Leave types

| Type | Days |
|------|------|
| Annual | 20 |
| Sick | 10 |

## Security

Report incidents to the security team within one hour.
"""


# ---------------------------------------------------------------- fakes
class FakeEmbedder:
    name = "fake-embedder"
    dimension = EMBEDDING_DIM

    @staticmethod
    def _vector(text: str) -> list[float]:
        seed = hashlib.sha256(text.encode()).digest()
        return [((seed[i % 32] + i) % 17) / 17.0 for i in range(EMBEDDING_DIM)]

    async def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    async def embed_query(self, text: str) -> list[float]:
        return self._vector(text)


class _Subscription:
    def __init__(self, broker: InMemoryBroker, workspace_id: uuid.UUID) -> None:
        self._broker, self._workspace_id = broker, workspace_id
        self.queue: asyncio.Queue[ProgressEvent | None] = asyncio.Queue()

    async def start(self) -> None:
        self._broker.subscribers.append(self)

    async def events(self) -> AsyncIterator[ProgressEvent]:
        while (event := await self.queue.get()) is not None:
            yield event

    async def close(self) -> None:
        if self in self._broker.subscribers:
            self._broker.subscribers.remove(self)


class InMemoryBroker:
    def __init__(self) -> None:
        self.published: list[ProgressEvent] = []
        self.subscribers: list[_Subscription] = []

    async def publish(self, event: ProgressEvent) -> None:
        self.published.append(event)
        for sub in self.subscribers:
            if sub._workspace_id == event.workspace_id:
                sub.queue.put_nowait(event)

    def subscribe(self, workspace_id: uuid.UUID) -> _Subscription:
        return _Subscription(self, workspace_id)


class InlineQueue:
    """Collects jobs; ``drain`` runs them through the real pipeline."""

    def __init__(self) -> None:
        self.pending: list[uuid.UUID] = []
        self.pipeline: IngestionPipeline | None = None

    async def enqueue(self, document_id: uuid.UUID) -> None:
        self.pending.append(document_id)

    async def drain(self) -> None:
        assert self.pipeline is not None
        while self.pending:
            await self.pipeline.run(self.pending.pop(0))


# ---------------------------------------------------------------- fixtures
@pytest.fixture
def broker() -> InMemoryBroker:
    return InMemoryBroker()


@pytest.fixture
def queue() -> InlineQueue:
    return InlineQueue()


@pytest.fixture
async def app(
    migrated_database_url: str,
    outbox: RecordingEmailSender,
    tmp_path: Path,
    broker: InMemoryBroker,
    queue: InlineQueue,
) -> AsyncIterator[FastAPI]:
    from sqlalchemy import text

    from app.db.base import Base

    application = create_app(make_settings(database_url=migrated_database_url, max_upload_mb=1))
    storage = LocalStorage(tmp_path / "uploads")
    application.state.storage = storage
    application.state.ingestion_queue = queue
    application.dependency_overrides[get_email_sender] = lambda: outbox
    application.dependency_overrides[get_progress_broker] = lambda: broker
    async with application.router.lifespan_context(application):
        queue.pipeline = IngestionPipeline(
            database=application.state.db,
            storage=storage,
            embedder=FakeEmbedder(),
            broker=broker,
            chunker=StructureAwareChunker(
                ApproximateTokenizer(), ChunkingConfig(chunk_size=40, overlap_ratio=0.15)
            ),
            ocr=None,
        )
        yield application
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        async with application.state.db.engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


async def sign_in(client: httpx.AsyncClient, email: str) -> str:
    """Register + log in with a bearer token; returns the personal workspace id."""
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": "T"}
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    workspaces = (await client.get("/api/v1/workspaces")).json()
    workspace_id: str = workspaces[0]["id"]
    return workspace_id


async def upload(
    client: httpx.AsyncClient, workspace_id: str, *files: tuple[str, bytes]
) -> httpx.Response:
    return await client.post(
        f"/api/v1/workspaces/{workspace_id}/documents",
        files=[("files", (name, data, "application/octet-stream")) for name, data in files],
    )


# ---------------------------------------------------------------- tests
async def test_upload_ingest_and_index(
    app: FastAPI, queue: InlineQueue, broker: InMemoryBroker
) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        workspaces = (await client.get("/api/v1/workspaces")).json()
        assert workspaces[0]["role"] == "owner"

        response = await upload(client, ws, ("handbook.md", HANDBOOK))
        assert response.status_code == 202, response.text
        [result] = response.json()
        assert result["duplicate"] is False
        document = result["document"]
        assert document["status"] == "queued"
        assert document["title"] == "handbook"
        assert document["file_type"] == "md"

        await queue.drain()

        detail = (await client.get(f"/api/v1/workspaces/{ws}/documents/{document['id']}")).json()
        assert detail["status"] == "ready"
        assert detail["progress"] == 100
        assert detail["language"] == "en"
        assert detail["processed_at"] is not None

    statuses = [e.status for e in broker.published if str(e.document_id) == document["id"]]
    assert statuses[0] == DocumentStatus.QUEUED
    assert DocumentStatus.EMBEDDING in statuses
    assert statuses[-1] == DocumentStatus.READY

    async with app.state.db.session() as session:
        chunks = list(
            (await session.scalars(select(Chunk).where(Chunk.document_id == document["id"]))).all()
        )
        pages = await session.scalar(select(func.count()).select_from(DocumentPage))
    parents = {c.id: c for c in chunks if c.level is ChunkLevel.PARENT}
    children = [c for c in chunks if c.level is ChunkLevel.CHILD]
    assert parents and children
    assert all(c.parent_id in parents for c in children)
    assert all(c.embedding is not None and len(c.embedding) == EMBEDDING_DIM for c in children)
    assert all(c.embedding is None for c in parents.values())
    table = next(c for c in children if c.chunk_type is ChunkType.TABLE)
    assert table.heading_path == ["Employee Handbook", "Leave policy"]
    assert "| Sick | 10 |" in table.content
    assert all(c.token_count > 0 and c.language == "en" for c in children)
    assert pages is not None


async def test_duplicate_content_is_detected(app: FastAPI, queue: InlineQueue) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        first = (await upload(client, ws, ("a.md", HANDBOOK))).json()[0]
        second = (await upload(client, ws, ("renamed.md", HANDBOOK))).json()[0]
        assert second["duplicate"] is True
        assert second["document"]["id"] == first["document"]["id"]
        both = (await upload(client, ws, ("x.txt", b"one"), ("y.txt", b"one"))).json()
        assert [r["duplicate"] for r in both] == [False, True]
    assert len(queue.pending) == 2


async def test_upload_validation(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        bad_type = await upload(client, ws, ("tool.exe", b"MZ"))
        assert bad_type.status_code == 415
        assert bad_type.json()["error"]["code"] == "unsupported_media_type"

        disguised = await upload(client, ws, ("report.pdf", b"<html></html>"))
        assert disguised.status_code == 415

        too_big = await upload(client, ws, ("big.txt", b"a" * (1024 * 1024 + 1)))
        assert too_big.status_code == 413

        # All-or-nothing: one bad file rejects the whole batch.
        mixed = await upload(client, ws, ("ok.txt", b"fine"), ("bad.exe", b"MZ"))
        assert mixed.status_code == 415
        listing = (await client.get(f"/api/v1/workspaces/{ws}/documents")).json()
        assert listing["total"] == 0


async def test_workspace_isolation_and_roles(app: FastAPI) -> None:
    async with make_client(app) as owner, make_client(app) as outsider, make_client(app) as viewer:
        ws = await sign_in(owner, "owner@example.com")
        await sign_in(outsider, "outsider@example.com")
        await sign_in(viewer, "viewer@example.com")
        doc = (await upload(owner, ws, ("notes.txt", b"secret notes"))).json()[0]["document"]

        assert (await outsider.get(f"/api/v1/workspaces/{ws}/documents")).status_code == 404
        assert (
            await outsider.get(f"/api/v1/workspaces/{ws}/documents/{doc['id']}")
        ).status_code == 404

        async with app.state.db.session() as session:
            viewer_id = await session.scalar(
                select(User.id).where(User.email == "viewer@example.com")
            )
            session.add(
                WorkspaceMember(
                    workspace_id=uuid.UUID(ws), user_id=viewer_id, role=WorkspaceRole.VIEWER
                )
            )
            await session.commit()

        assert (await viewer.get(f"/api/v1/workspaces/{ws}/documents")).json()["total"] == 1
        forbidden = await upload(viewer, ws, ("v.txt", b"viewer upload"))
        assert forbidden.status_code == 403
        assert (
            await viewer.delete(f"/api/v1/workspaces/{ws}/documents/{doc['id']}")
        ).status_code == 403


async def test_list_filters_and_search(app: FastAPI, queue: InlineQueue) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await upload(client, ws, ("budget_2024.txt", b"budget"), ("handbook.md", HANDBOOK))
        await queue.drain()
        base = f"/api/v1/workspaces/{ws}/documents"
        assert (await client.get(base)).json()["total"] == 2
        assert [d["title"] for d in (await client.get(f"{base}?q=budget")).json()["items"]] == [
            "budget 2024"
        ]
        assert (await client.get(f"{base}?file_type=md")).json()["total"] == 1
        assert (await client.get(f"{base}?status=queued")).json()["total"] == 0
        assert (await client.get(f"{base}?q=%25")).json()["total"] == 0  # LIKE wildcards escaped
        page = (await client.get(f"{base}?limit=1&offset=1")).json()
        assert len(page["items"]) == 1 and page["total"] == 2


async def test_file_preview_headers(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        doc = (await upload(client, ws, ("notes.txt", b"hello preview"))).json()[0]["document"]
        response = await client.get(f"/api/v1/workspaces/{ws}/documents/{doc['id']}/file")
    assert response.status_code == 200
    assert response.content == b"hello preview"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-security-policy"] == "sandbox"
    assert response.headers["content-disposition"].startswith("inline;")


async def test_delete_removes_chunks(app: FastAPI, queue: InlineQueue) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        doc = (await upload(client, ws, ("handbook.md", HANDBOOK))).json()[0]["document"]
        await queue.drain()
        url = f"/api/v1/workspaces/{ws}/documents/{doc['id']}"
        assert (await client.delete(url)).status_code == 204
        assert (await client.get(url)).status_code == 404
        assert (await client.get(f"/api/v1/workspaces/{ws}/documents")).json()["total"] == 0
    async with app.state.db.session() as session:
        remaining = await session.scalar(select(func.count()).select_from(Chunk))
    assert remaining == 0


async def test_reprocess_replaces_chunks_and_failures_are_reported(
    app: FastAPI, queue: InlineQueue
) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        doc = (await upload(client, ws, ("handbook.md", HANDBOOK))).json()[0]["document"]
        url = f"/api/v1/workspaces/{ws}/documents/{doc['id']}"
        # Still queued -> cannot reprocess yet.
        assert (await client.post(f"{url}/reprocess")).status_code == 409
        await queue.drain()

        async with app.state.db.session() as session:
            before = await session.scalar(select(func.count()).select_from(Chunk))

        again = await client.post(f"{url}/reprocess")
        assert again.status_code == 202
        assert again.json()["status"] == "queued"
        await queue.drain()
        async with app.state.db.session() as session:
            after = await session.scalar(select(func.count()).select_from(Chunk))
        assert after == before  # replaced, not duplicated

        # A permanent failure is stored with a readable message.
        assert queue.pipeline is not None
        await queue.pipeline.mark_failed(uuid.UUID(doc["id"]), "No readable text was found.")
        failed = (await client.get(url)).json()
        assert failed["status"] == "failed"
        assert failed["error_message"] == "No readable text was found."


async def test_empty_text_document_fails_permanently(app: FastAPI, queue: InlineQueue) -> None:
    from app.services.ingestion.errors import IngestionError

    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        doc = (await upload(client, ws, ("blank.txt", b"   \n\n  "))).json()[0]["document"]
        assert queue.pipeline is not None
        with pytest.raises(IngestionError):
            await queue.drain()
    async with app.state.db.session() as session:
        stored = await session.get(Document, uuid.UUID(doc["id"]))
    assert stored is not None and stored.status is not DocumentStatus.READY


async def test_status_stream_sends_snapshot_then_live_events(
    app: FastAPI, broker: InMemoryBroker
) -> None:
    from app.api.v1.documents import document_events
    from app.services.documents import DocumentService

    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        doc = (await upload(client, ws, ("notes.txt", b"stream me"))).json()[0]["document"]

    async with app.state.db.session() as session:
        user = await session.scalar(select(User).where(User.email == "ada@example.com"))
        assert user is not None
        service = DocumentService(
            session, app.state.settings, app.state.storage, app.state.ingestion_queue, broker
        )
        response = await document_events(uuid.UUID(ws), user, service, broker)
        stream = response.body_iterator
        snapshot = await anext(stream)  # type: ignore[call-overload]
        assert snapshot["event"] == "status"
        assert json.loads(snapshot["data"])["status"] == "queued"

        await broker.publish(
            ProgressEvent(uuid.UUID(ws), uuid.UUID(doc["id"]), DocumentStatus.PARSING, 5)
        )
        live = await asyncio.wait_for(anext(stream), timeout=2)  # type: ignore[call-overload]
        assert json.loads(live["data"])["status"] == "parsing"
        await stream.aclose()  # type: ignore[attr-defined]
    assert broker.subscribers == []
