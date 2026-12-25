"""Hybrid retrieval and grounded answers against a real Postgres + pgvector.

Documents go through the real ingestion pipeline; models are deterministic fakes
(bag-of-words embeddings, word-overlap re-ranker, scripted LLM).
"""

from __future__ import annotations

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, text

from app.api.deps import get_email_sender, get_progress_broker
from app.db.base import Base
from app.db.models import Message, MessageRole, QueryLog, QueryStatus, User
from app.main import create_app
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.llm_providers.fallback import FallbackLLM
from app.services.retrieval.scope import SearchScope
from app.services.retrieval.service import RetrievalConfig, RetrievalService
from app.services.storage import LocalStorage
from app.services.tokenization import ApproximateTokenizer
from app.tests.conftest import make_settings
from app.tests.fakes import (
    BagOfWordsEmbedder,
    InlineQueue,
    InMemoryBroker,
    OverlapReranker,
    ScriptedLLM,
)
from app.tests.integration.conftest import RecordingEmailSender, make_client

PASSWORD = "analytical-engine-1843"
HANDBOOK = b"""# Employee Handbook

## Leave policy

Employees receive twenty days of paid leave per year. Unused leave carries over.

## Security

Report security incidents to the security team within one hour.
"""
FINANCE = b"Invoice XJ42 has a total amount of 5000 rupees. Payment is due within thirty days."
QUESTION = "How many days of paid leave do employees receive?"


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM()


@pytest.fixture
async def app(
    migrated_database_url: str,
    outbox: RecordingEmailSender,
    tmp_path: Path,
    llm: ScriptedLLM,
) -> AsyncIterator[FastAPI]:
    settings = make_settings(database_url=migrated_database_url, groundedness_check_enabled=True)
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
        queue.pipeline = IngestionPipeline(
            database=application.state.db,
            storage=storage,
            embedder=embedder,
            broker=broker,
            chunker=StructureAwareChunker(ApproximateTokenizer(), ChunkingConfig(chunk_size=60)),
            ocr=None,
        )
        yield application
        tables = ", ".join(table.name for table in Base.metadata.sorted_tables)
        async with application.state.db.engine.begin() as conn:
            await conn.execute(text(f"TRUNCATE {tables} CASCADE"))


async def sign_in(client: httpx.AsyncClient, email: str) -> str:
    await client.post(
        "/api/v1/auth/register", json={"email": email, "password": PASSWORD, "full_name": "T"}
    )
    login = await client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    client.headers["Authorization"] = f"Bearer {login.json()['access_token']}"
    workspace_id: str = (await client.get("/api/v1/workspaces")).json()[0]["id"]
    return workspace_id


async def add_documents(app: FastAPI, client: httpx.AsyncClient, ws: str) -> dict[str, str]:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/documents",
        files=[
            ("files", ("handbook.md", HANDBOOK, "text/markdown")),
            ("files", ("finance.txt", FINANCE, "text/plain")),
        ],
    )
    assert response.status_code == 202, response.text
    await app.state.ingestion_queue.drain()
    return {r["document"]["title"]: r["document"]["id"] for r in response.json()}


def sse_events(body: str) -> list[tuple[str, dict[str, Any]]]:
    events = []
    for block in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data.append(line[5:].strip())
        if name and data:
            events.append((name, json.loads("\n".join(data))))
    return events


async def ask(
    client: httpx.AsyncClient, ws: str, thread: str, question: str, **extra: Any
) -> list[tuple[str, dict[str, Any]]]:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/threads/{thread}/ask", json={"question": question, **extra}
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return sse_events(response.text)


async def new_thread(client: httpx.AsyncClient, ws: str) -> str:
    response = await client.post(f"/api/v1/workspaces/{ws}/threads", json={})
    assert response.status_code == 201
    thread_id: str = response.json()["id"]
    return thread_id


# ---------------------------------------------------------------- retrieval
async def test_hybrid_search_finds_the_right_passage(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        found = (
            await client.post(f"/api/v1/workspaces/{ws}/search", json={"query": QUESTION})
        ).json()
        assert found["found"] is True
        assert "twenty days of paid leave" in found["hits"][0]["content"]
        assert found["hits"][0]["heading_path"] == ["Employee Handbook", "Leave policy"]

        # An exact code only the keyword index knows well.
        code = (await client.post(f"/api/v1/workspaces/{ws}/search", json={"query": "XJ42"})).json()
        assert code["hits"][0]["document_title"] == "finance"

        unrelated = (
            await client.post(
                f"/api/v1/workspaces/{ws}/search", json={"query": "capital of France"}
            )
        ).json()
        assert unrelated["found"] is False


async def test_filters_narrow_results(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        docs = await add_documents(app, client, ws)
        url = f"/api/v1/workspaces/{ws}/search"
        only_txt = (
            await client.post(url, json={"query": QUESTION, "filters": {"file_types": ["txt"]}})
        ).json()
        assert {h["document_title"] for h in only_txt["hits"]} <= {"finance"}
        only_finance = (
            await client.post(
                url, json={"query": "leave", "filters": {"document_ids": [docs["finance"]]}}
            )
        ).json()
        assert all(h["document_title"] == "finance" for h in only_finance["hits"])
        future = (
            await client.post(
                url, json={"query": QUESTION, "filters": {"uploaded_from": "2999-01-01T00:00:00Z"}}
            )
        ).json()
        assert future["hits"] == []


async def test_retrieval_sql_enforces_access_control(app: FastAPI) -> None:
    """Even a caller that skips the service checks cannot read another workspace."""
    async with make_client(app) as owner, make_client(app) as intruder:
        ws_a = await sign_in(owner, "owner@example.com")
        ws_b = await sign_in(intruder, "intruder@example.com")
        docs = await add_documents(app, owner, ws_a)

        # Through the API: not a member -> 404.
        denied = await intruder.post(f"/api/v1/workspaces/{ws_a}/search", json={"query": QUESTION})
        assert denied.status_code == 404

        async with app.state.db.session() as session:
            intruder_id = await session.scalar(
                select(User.id).where(User.email == "intruder@example.com")
            )
            assert intruder_id is not None
            service = RetrievalService(
                session,
                BagOfWordsEmbedder(),
                OverlapReranker(),
                RetrievalConfig(iterative_scan=False),
            )
            # Directly, naming workspace A: the membership predicate returns nothing.
            stolen = await service.retrieve(QUESTION, SearchScope(uuid.UUID(ws_a), intruder_id))
            assert stolen.candidates == []
            # Own workspace, but filtering on A's document ids: still nothing.
            smuggled = await service.retrieve(
                QUESTION,
                SearchScope(
                    uuid.UUID(ws_b),
                    intruder_id,
                    document_ids=tuple(uuid.UUID(d) for d in docs.values()),
                ),
            )
            assert smuggled.candidates == []


async def test_deleted_documents_are_not_retrieved(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        docs = await add_documents(app, client, ws)
        await client.delete(f"/api/v1/workspaces/{ws}/documents/{docs['handbook']}")
        result = (
            await client.post(f"/api/v1/workspaces/{ws}/search", json={"query": QUESTION})
        ).json()
        assert all(h["document_title"] != "handbook" for h in result["hits"])


# ---------------------------------------------------------------- answers
async def test_ask_streams_a_grounded_cited_answer(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        docs = await add_documents(app, client, ws)
        thread = await new_thread(client, ws)

        events = await ask(client, ws, thread, QUESTION)
        names = [name for name, _ in events]
        assert names[0] == "status"
        assert "start" in names and "citations" in names
        assert names[-1] == "done"
        assert names.index("token") < names.index("citations") < names.index("done")

        streamed = "".join(data["text"] for name, data in events if name == "token")
        message = events[-1][1]["message"]
        assert message["content"] == streamed.strip()
        assert "twenty days of paid leave" in message["content"]
        assert message["not_found"] is False
        assert message["groundedness_score"] == 1.0
        assert message["language"] == "en"
        [citation] = message["citations"]
        assert citation["index"] == 1
        assert citation["document_id"] == docs["handbook"]
        assert citation["heading_path"] == ["Employee Handbook", "Leave policy"]
        assert "twenty days" in citation["snippet"]

        history = (await client.get(f"/api/v1/workspaces/{ws}/threads/{thread}/messages")).json()
        assert [m["role"] for m in history["items"]] == ["user", "assistant"]
        thread_row = (await client.get(f"/api/v1/workspaces/{ws}/threads/{thread}")).json()
        assert thread_row["title"] == QUESTION[:80]

    async with app.state.db.session() as session:
        log = await session.scalar(select(QueryLog))
    assert log is not None
    assert log.status is QueryStatus.ANSWERED
    assert log.model == "fake-model" and log.provider == "fake"
    assert log.num_chunks is not None and log.num_chunks >= 1
    assert log.top_rerank_score is not None and log.top_rerank_score >= 0.2
    assert log.total_ms is not None and log.tokens_in and log.tokens_in >= 100
    assert log.message_id is not None


async def test_follow_up_questions_are_rewritten(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        thread = await new_thread(client, ws)
        await ask(client, ws, thread, QUESTION)
        assert not any(c.startswith("Rewrite") for c in llm.calls)  # no history yet

        events = await ask(client, ws, thread, "Does it carry over?")
        start = next(data for name, data in events if name == "start")
        assert start["standalone_question"] == "Does it carry over? (about paid leave)"
        assert any(c.startswith("Rewrite") for c in llm.calls)


async def test_multi_query_expansion(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        thread = await new_thread(client, ws)
        events = await ask(client, ws, thread, QUESTION, multi_query=True)
        start = next(data for name, data in events if name == "start")
        assert start["query_variants"] == ["annual leave days", "vacation allowance"]


async def test_not_found_answer_with_suggestions(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        thread = await new_thread(client, ws)
        events = await ask(client, ws, thread, "What is the capital of France?")
        message = events[-1][1]["message"]
        assert message["not_found"] is True
        assert message["content"] == "I couldn't find this in your documents."
        assert message["citations"] == []
        assert message["suggestions"] == ["How many days of paid leave do employees get?"]

    async with app.state.db.session() as session:
        log = await session.scalar(select(QueryLog))
    assert log is not None and log.status is QueryStatus.NOT_FOUND


async def test_reply_language_follows_the_question(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        thread = await new_thread(client, ws)
        events = await ask(client, ws, thread, "फ्रांस की राजधानी क्या है?")
        start = next(data for name, data in events if name == "start")
        assert start["language"] == "hi"
        assert events[-1][1]["message"]["content"] == "I couldn't find this in your documents."


async def test_llm_outage_reports_an_error_event(app: FastAPI, llm: ScriptedLLM) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        await add_documents(app, client, ws)
        thread = await new_thread(client, ws)
        llm.fail = True
        events = await ask(client, ws, thread, QUESTION)
        assert events[-1][0] == "error"
        assert events[-1][1]["code"] == "llm_unavailable"

    async with app.state.db.session() as session:
        log = await session.scalar(select(QueryLog))
        roles = list(await session.scalars(select(Message.role)))
    assert log is not None and log.status is QueryStatus.ERROR
    assert roles == [MessageRole.USER]  # the question is kept; no fake answer saved


async def test_no_llm_configured_is_503(app: FastAPI) -> None:
    app.state.llm = FallbackLLM([])
    async with make_client(app) as client:
        ws = await sign_in(client, "ada@example.com")
        thread = await new_thread(client, ws)
        response = await client.post(
            f"/api/v1/workspaces/{ws}/threads/{thread}/ask", json={"question": QUESTION}
        )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"


# ---------------------------------------------------------------- threads
async def test_thread_management_and_isolation(app: FastAPI) -> None:
    async with make_client(app) as owner, make_client(app) as other:
        ws = await sign_in(owner, "owner@example.com")
        await sign_in(other, "other@example.com")
        base = f"/api/v1/workspaces/{ws}/threads"
        first = (await owner.post(base, json={"title": "Budget questions"})).json()
        await owner.post(base, json={})

        listing = (await owner.get(base)).json()
        assert listing["total"] == 2
        assert (await owner.get(f"{base}?q=budget")).json()["total"] == 1

        renamed = await owner.patch(f"{base}/{first['id']}", json={"title": "Q3 budget"})
        assert renamed.json()["title"] == "Q3 budget"
        assert (await owner.patch(f"{base}/{first['id']}", json={"title": "  "})).status_code == 422

        assert (await other.get(f"{base}/{first['id']}")).status_code == 404
        assert (await other.get(base)).status_code == 404

        assert (await owner.delete(f"{base}/{first['id']}")).status_code == 204
        assert (await owner.get(f"{base}/{first['id']}")).status_code == 404
        assert (await owner.get(base)).json()["total"] == 1
