"""Phase 6 end to end: workspaces & roles, invitations, feedback, notes, export,
the semantic answer cache and rate limiting.

Real Postgres + pgvector and the real ingestion pipeline; Redis is replaced by an
in-memory fake so cache and limiter state is per test.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from app.api.deps import get_email_sender, get_progress_broker
from app.db.base import Base
from app.db.models import Feedback, QueryLog
from app.main import create_app
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.llm_providers.fallback import FallbackLLM
from app.services.storage import LocalStorage
from app.services.tokenization import ApproximateTokenizer
from app.tests.conftest import make_settings
from app.tests.fakes import (
    BagOfWordsEmbedder,
    FakeRedis,
    InlineQueue,
    InMemoryBroker,
    OverlapReranker,
    ScriptedLLM,
)
from app.tests.integration.conftest import RecordingEmailSender, make_client
from app.tests.integration.test_chat import FINANCE, HANDBOOK, PASSWORD, QUESTION, ask, sign_in

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM()


@pytest.fixture
async def app(
    migrated_database_url: str, outbox: RecordingEmailSender, tmp_path: Path, llm: ScriptedLLM
) -> AsyncIterator[FastAPI]:
    settings = make_settings(
        database_url=migrated_database_url,
        groundedness_check_enabled=True,
        answer_cache_enabled=True,
        rate_limit_enabled=True,
        rate_limit_ask="4/minute",
        rate_limit_login="1000/minute",
        rate_limit_register="1000/minute",
    )
    application = create_app(settings)
    storage, queue, broker = LocalStorage(tmp_path), InlineQueue(), InMemoryBroker()
    embedder, reranker = BagOfWordsEmbedder(), OverlapReranker()
    application.state.storage = storage
    application.state.ingestion_queue = queue
    application.state.embedder = embedder
    application.state.reranker = reranker
    application.state.llm = FallbackLLM([llm])
    application.dependency_overrides[get_email_sender] = lambda: outbox
    application.dependency_overrides[get_progress_broker] = lambda: broker
    async with application.router.lifespan_context(application):
        real_redis = application.state.redis
        application.state.redis = FakeRedis()
        queue.pipeline = IngestionPipeline(
            database=application.state.db,
            storage=storage,
            embedder=embedder,
            broker=broker,
            chunker=StructureAwareChunker(ApproximateTokenizer(), ChunkingConfig(chunk_size=60)),
            ocr=None,
        )
        try:
            yield application
        finally:
            application.state.redis = real_redis
            tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
            async with application.state.db.engine.begin() as conn:
                await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


async def upload(app: FastAPI, client: httpx.AsyncClient, ws: str, name: str, body: bytes) -> str:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/documents", files=[("files", (name, body, "text/plain"))]
    )
    assert response.status_code == 202, response.text
    await app.state.ingestion_queue.drain()
    document_id: str = response.json()[0]["document"]["id"]
    return document_id


async def new_thread(client: httpx.AsyncClient, ws: str) -> str:
    thread_id: str = (await client.post(f"/api/v1/workspaces/{ws}/threads", json={})).json()["id"]
    return thread_id


def answer_of(events: list[tuple[str, dict[str, object]]]) -> dict[str, object]:
    message = next(data for name, data in events if name == "done")["message"]
    assert isinstance(message, dict)
    return message


# -- workspaces, roles and invitations ------------------------------------------------------


async def test_workspace_lifecycle_and_owner_rules(app: FastAPI) -> None:
    async with make_client(app) as owner:
        personal = await sign_in(owner, "owner@example.com")
        created = await owner.post("/api/v1/workspaces", json={"name": "Legal", "description": "x"})
        assert created.status_code == 201 and created.json()["role"] == "owner"
        ws = created.json()["id"]

        renamed = await owner.patch(f"/api/v1/workspaces/{ws}", json={"name": "Legal team"})
        assert renamed.json()["name"] == "Legal team"
        names = [w["name"] for w in (await owner.get("/api/v1/workspaces")).json()]
        assert "Legal team" in names

        # The only owner can neither leave nor demote themself.
        me = (await owner.get("/api/v1/auth/me")).json()["id"]
        leave = await owner.delete(f"/api/v1/workspaces/{ws}/members/{me}")
        assert leave.status_code == 400 and "owner" in leave.json()["error"]["message"]
        assert (
            await owner.patch(f"/api/v1/workspaces/{ws}/members/{me}", json={"role": "viewer"})
        ).status_code == 400

        assert (await owner.delete(f"/api/v1/workspaces/{ws}")).status_code == 204
        assert (await owner.get(f"/api/v1/workspaces/{ws}")).status_code == 404
        # ...but the last remaining workspace cannot be deleted.
        last = await owner.delete(f"/api/v1/workspaces/{personal}")
        assert last.status_code == 400


async def test_invite_existing_user_roles_and_removal(
    app: FastAPI, outbox: RecordingEmailSender
) -> None:
    async with make_client(app) as owner, make_client(app) as bob:
        ws = await sign_in(owner, "owner2@example.com")
        await sign_in(bob, "bob@example.com")
        bob_id = (await bob.get("/api/v1/auth/me")).json()["id"]

        added = await owner.post(
            f"/api/v1/workspaces/{ws}/invitations",
            json={"email": "Bob@Example.com", "role": "viewer"},
        )
        assert added.status_code == 201 and added.json()["status"] == "added"
        assert added.json()["member"]["role"] == "viewer"
        assert added.json()["email_sent"] is True and added.json()["invite_url"] is None
        assert outbox.added[-1][0] == "bob@example.com" and outbox.added[-1][1].endswith(f"/w/{ws}")
        again = await owner.post(
            f"/api/v1/workspaces/{ws}/invitations", json={"email": "bob@example.com"}
        )
        assert again.status_code == 409

        # Viewers can read but not manage or upload.
        members = (await bob.get(f"/api/v1/workspaces/{ws}/members")).json()
        assert [m["role"] for m in members] == ["owner", "viewer"]
        assert (await bob.get(f"/api/v1/workspaces/{ws}/invitations")).status_code == 403
        assert (
            await bob.post(f"/api/v1/workspaces/{ws}/invitations", json={"email": "c@example.com"})
        ).status_code == 403
        upload_attempt = await bob.post(
            f"/api/v1/workspaces/{ws}/documents",
            files=[("files", ("a.txt", b"hello world", "text/plain"))],
        )
        assert upload_attempt.status_code == 403

        # Promote to owner: now the original owner may step down.
        promoted = await owner.patch(
            f"/api/v1/workspaces/{ws}/members/{bob_id}", json={"role": "owner"}
        )
        assert promoted.json()["role"] == "owner"
        owner_id = (await owner.get("/api/v1/auth/me")).json()["id"]
        demoted = await bob.patch(
            f"/api/v1/workspaces/{ws}/members/{owner_id}", json={"role": "editor"}
        )
        assert demoted.status_code == 200 and demoted.json()["role"] == "editor"

        # Removing someone takes their access away at once.
        assert (await bob.delete(f"/api/v1/workspaces/{ws}/members/{owner_id}")).status_code == 204
        assert (await owner.get(f"/api/v1/workspaces/{ws}")).status_code == 404


async def test_invitation_link_for_new_account(app: FastAPI, outbox: RecordingEmailSender) -> None:
    async with make_client(app) as owner:
        ws = await sign_in(owner, "owner3@example.com")
        invited = await owner.post(
            f"/api/v1/workspaces/{ws}/invitations",
            json={"email": "new@example.com", "role": "editor"},
        )
        assert invited.status_code == 201 and invited.json()["status"] == "invited"
        pending = (await owner.get(f"/api/v1/workspaces/{ws}/invitations")).json()
        assert [p["email"] for p in pending] == ["new@example.com"]

        to, url = outbox.invitations[-1]
        assert invited.json()["email_sent"] is True and invited.json()["invite_url"] == url
        assert "invite_url" not in pending[0]  # shown once, to the person who invited
        assert to == "new@example.com" and "/invite?token=" in url
        token = parse_qs(urlparse(url).query)["token"][0]

    async with make_client(app) as stranger:
        await sign_in(stranger, "someone-else@example.com")
        wrong = await stranger.post("/api/v1/invitations/accept", json={"token": token})
        assert wrong.status_code == 403

    async with make_client(app) as new_user:
        personal = await sign_in(new_user, "new@example.com")
        preview = await new_user.get("/api/v1/invitations/preview", params={"token": token})
        assert preview.json()["role"] == "editor"
        joined = await new_user.post("/api/v1/invitations/accept", json={"token": token})
        assert joined.status_code == 200 and joined.json()["id"] == ws
        assert joined.json()["role"] == "editor"
        ids = {w["id"] for w in (await new_user.get("/api/v1/workspaces")).json()}
        assert ids == {personal, ws}
        reused = await new_user.post("/api/v1/invitations/accept", json={"token": token})
        assert reused.status_code == 400 and reused.json()["error"]["code"] == "invalid_token"

    async with make_client(app) as owner_again:
        login = await owner_again.post(
            "/api/v1/auth/login", json={"email": "owner3@example.com", "password": PASSWORD}
        )
        owner_again.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
        # A revoked invitation cannot be used.
        outbox.delivers = False  # a mail failure is reported and the link still works
        unsent = await owner_again.post(
            f"/api/v1/workspaces/{ws}/invitations", json={"email": "late@example.com"}
        )
        assert unsent.status_code == 201 and unsent.json()["email_sent"] is False
        assert "/invite?token=" in unsent.json()["invite_url"]
        pending = (await owner_again.get(f"/api/v1/workspaces/{ws}/invitations")).json()
        late = next(p for p in pending if p["email"] == "late@example.com")
        revoked = await owner_again.delete(f"/api/v1/workspaces/{ws}/invitations/{late['id']}")
        assert revoked.status_code == 204
        _, late_url = outbox.invitations[-1]
        late_token = parse_qs(urlparse(late_url).query)["token"][0]
    async with make_client(app) as late_user:
        await sign_in(late_user, "late@example.com")
        refused = await late_user.post("/api/v1/invitations/accept", json={"token": late_token})
        assert refused.status_code == 400


# -- feedback, notes and export ------------------------------------------------------------------


async def test_feedback_notes_and_export(app: FastAPI) -> None:
    async with make_client(app) as owner, make_client(app) as viewer:
        ws = await sign_in(owner, "notes-owner@example.com")
        await sign_in(viewer, "notes-viewer@example.com")
        await owner.post(
            f"/api/v1/workspaces/{ws}/invitations",
            json={"email": "notes-viewer@example.com", "role": "viewer"},
        )
        await upload(app, owner, ws, "handbook.md", HANDBOOK)
        thread = await new_thread(owner, ws)
        answer = answer_of(await ask(owner, ws, thread, QUESTION))
        message_id = answer["id"]
        base = f"/api/v1/workspaces/{ws}/threads/{thread}"

        # Feedback: one per user and answer, replaceable, shown in the history.
        rated = await owner.put(
            f"{base}/messages/{message_id}/feedback", json={"rating": -1, "comment": "Too short"}
        )
        assert rated.status_code == 200 and rated.json()["rating"] == -1
        await owner.put(f"{base}/messages/{message_id}/feedback", json={"rating": 1})
        history = (await owner.get(f"{base}/messages")).json()["items"]
        assert history[1]["feedback"]["rating"] == 1 and history[1]["feedback"]["comment"] is None
        assert history[0]["feedback"] is None
        question_id = history[0]["id"]
        assert (
            await owner.put(f"{base}/messages/{question_id}/feedback", json={"rating": 1})
        ).status_code == 400
        assert (
            await owner.put(f"{base}/messages/{message_id}/feedback", json={"rating": 5})
        ).status_code == 422
        async with app.state.db.session() as session:
            stored = (await session.scalars(select(Feedback))).all()
        assert len(stored) == 1
        assert (await owner.delete(f"{base}/messages/{message_id}/feedback")).status_code == 204
        assert (await owner.delete(f"{base}/messages/{message_id}/feedback")).status_code == 404

        # Notes: pinned answers are visible to every member; only editors+ pin.
        pinned = await owner.post(
            f"/api/v1/workspaces/{ws}/notes",
            json={"thread_id": thread, "message_id": message_id, "note": "For onboarding"},
        )
        assert pinned.status_code == 201, pinned.text
        note = pinned.json()
        assert note["question"] == QUESTION and note["citations"]
        duplicate = await owner.post(
            f"/api/v1/workspaces/{ws}/notes", json={"thread_id": thread, "message_id": message_id}
        )
        assert duplicate.status_code == 409

        board = (await viewer.get(f"/api/v1/workspaces/{ws}/notes")).json()
        assert board["total"] == 1 and board["items"][0]["note"] == "For onboarding"
        assert board["items"][0]["created_by_name"] == "T"
        searched = (
            await viewer.get(f"/api/v1/workspaces/{ws}/notes", params={"q": "onboard"})
        ).json()
        assert searched["total"] == 1
        assert (
            await viewer.get(f"/api/v1/workspaces/{ws}/notes", params={"q": "nothing like it"})
        ).json()["total"] == 0
        # The viewer cannot see the owner's thread, pin it, or edit the note.
        assert (await viewer.get(f"{base}/messages")).status_code == 404
        viewer_pin = await viewer.post(
            f"/api/v1/workspaces/{ws}/notes", json={"thread_id": thread, "message_id": message_id}
        )
        assert viewer_pin.status_code == 403
        assert (
            await viewer.patch(f"/api/v1/workspaces/{ws}/notes/{note['id']}", json={"note": "x"})
        ).status_code == 403
        edited = await owner.patch(
            f"/api/v1/workspaces/{ws}/notes/{note['id']}", json={"note": "Updated"}
        )
        assert edited.json()["note"] == "Updated"

        # Export the conversation as Markdown.
        exported = await owner.get(f"{base}/export")
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("text/markdown")
        assert "attachment" in exported.headers["content-disposition"]
        assert QUESTION in exported.text and "**Sources**" in exported.text
        assert (await viewer.get(f"{base}/export")).status_code == 404

        assert (
            await owner.delete(f"/api/v1/workspaces/{ws}/notes/{note['id']}")
        ).status_code == 204
        assert (await viewer.get(f"/api/v1/workspaces/{ws}/notes")).json()["total"] == 0


# -- semantic cache and rate limits ------------------------------------------------------------


async def test_semantic_cache_replays_and_invalidates(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "cache@example.com")
        await upload(app, client, ws, "handbook.md", HANDBOOK)
        # Fresh threads: no history, so questions are not rewritten.
        first = answer_of(await ask(client, ws, await new_thread(client, ws), QUESTION))
        assert first["cached"] is False
        calls_after_first = len(llm.calls)

        # Same question in other words (same content words) -> replayed, no LLM calls.
        events = await ask(
            client,
            ws,
            await new_thread(client, ws),
            "how many DAYS of paid leave do employees receive",
        )
        start = next(data for name, data in events if name == "start")
        second = answer_of(events)
        assert start["cached"] is True and second["cached"] is True
        assert second["content"] == first["content"]
        assert second["citations"] == first["citations"]
        assert len(llm.calls) == calls_after_first
        async with app.state.db.session() as session:
            logs = (await session.scalars(select(QueryLog).order_by(QueryLog.created_at))).all()
        assert [log.cache_hit for log in logs] == [False, True]

        # A document change invalidates every cached answer of the workspace.
        await upload(app, client, ws, "finance.txt", FINANCE)
        third = answer_of(await ask(client, ws, await new_thread(client, ws), QUESTION))
        assert third["cached"] is False
        assert len(llm.calls) > calls_after_first


async def test_ask_is_rate_limited_per_user(app: FastAPI) -> None:
    async with make_client(app) as client, make_client(app) as other:
        ws = await sign_in(client, "limit@example.com")
        other_ws = await sign_in(other, "limit-other@example.com")
        thread = await new_thread(client, ws)
        for i in range(4):  # RATE_LIMIT_ASK=4/minute in this test app
            response = await client.post(
                f"/api/v1/workspaces/{ws}/threads/{thread}/ask", json={"question": f"Question {i}?"}
            )
            assert response.status_code == 200
        blocked = await client.post(
            f"/api/v1/workspaces/{ws}/threads/{thread}/ask", json={"question": "One more?"}
        )
        assert blocked.status_code == 429
        assert blocked.json()["error"]["code"] == "rate_limited"
        assert 1 <= int(blocked.headers["Retry-After"]) <= 60
        # Another user is unaffected.
        other_thread = await new_thread(other, other_ws)
        allowed = await other.post(
            f"/api/v1/workspaces/{other_ws}/threads/{other_thread}/ask", json={"question": "Hi?"}
        )
        assert allowed.status_code == 200
