"""Phase 5 end to end: query routes, languages, insights, voice.

Real Postgres + pgvector and the real ingestion pipeline; deterministic fake models.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from app.api.deps import get_email_sender, get_progress_broker
from app.db.base import Base
from app.main import create_app
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.ingestion.pipeline import IngestionPipeline
from app.services.llm_providers.fallback import FallbackLLM
from app.services.storage import LocalStorage
from app.services.tokenization import ApproximateTokenizer
from app.tests.conftest import make_settings
from app.tests.fakes import (
    BagOfWordsEmbedder,
    FakeTranscriber,
    InlineQueue,
    InMemoryBroker,
    OverlapReranker,
    ScriptedLLM,
)
from app.tests.integration.conftest import RecordingEmailSender, make_client
from app.tests.integration.test_chat import HANDBOOK, ask, sign_in

SALES = b"""# Sales report

Quarterly revenue by region is shown below.

Table 1: Revenue by region

| Region | Quarter | Revenue |
| --- | --- | --- |
| North | Q1 | 1,200 |
| South | Q1 | 800 |
| North | Q2 | 1,500 |
| South | Q2 | 900 |
"""
INVOICE = b"Invoice XJ42 issued on 2024-03-05. The total amount due is 5,000 rupees."

pytestmark = pytest.mark.filterwarnings("ignore::DeprecationWarning")


@pytest.fixture
def llm() -> ScriptedLLM:
    return ScriptedLLM()


@pytest.fixture
async def app(
    migrated_database_url: str, outbox: RecordingEmailSender, tmp_path: Path, llm: ScriptedLLM
) -> AsyncIterator[FastAPI]:
    settings = make_settings(database_url=migrated_database_url, groundedness_check_enabled=True)
    application = create_app(settings)
    storage, queue, broker = LocalStorage(tmp_path), InlineQueue(), InMemoryBroker()
    embedder, reranker = BagOfWordsEmbedder(), OverlapReranker()
    application.state.storage = storage
    application.state.ingestion_queue = queue
    application.state.transcriber = FakeTranscriber()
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


async def upload(
    app: FastAPI, client: httpx.AsyncClient, ws: str, *files: tuple[str, bytes, str]
) -> dict[str, str]:
    response = await client.post(
        f"/api/v1/workspaces/{ws}/documents", files=[("files", f) for f in files]
    )
    assert response.status_code == 202, response.text
    await app.state.ingestion_queue.drain()
    return {r["document"]["title"]: r["document"]["id"] for r in response.json()}


async def new_thread(client: httpx.AsyncClient, ws: str) -> str:
    thread_id: str = (await client.post(f"/api/v1/workspaces/{ws}/threads", json={})).json()["id"]
    return thread_id


def done_message(events: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    assert events[-1][0] == "done", events
    message: dict[str, Any] = events[-1][1]["message"]
    return message


async def test_summary_route_reads_the_whole_document(app: FastAPI, llm: ScriptedLLM) -> None:
    llm.route, llm.route_documents = "summary", ["handbook"]
    async with make_client(app) as client:
        ws = await sign_in(client, "summary@example.com")
        await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown"))
        events = await ask(client, ws, await new_thread(client, ws), "Summarise the handbook")
    assert dict(events)["start"]["route"] == "summary"
    message = done_message(events)
    assert message["route"] == "summary"
    details = message["route_details"]
    assert details["documents"] == ["handbook"] and details["strategy"] == "direct"
    # Both sections reach the model, not just the best-matching passage.
    assert "twenty days" in llm.prompts[-1] and "security incidents" in llm.prompts[-1]
    assert message["citations"]


async def test_compare_route_retrieves_per_document(app: FastAPI, llm: ScriptedLLM) -> None:
    llm.route = "compare"
    async with make_client(app) as client:
        ws = await sign_in(client, "compare@example.com")
        docs = await upload(
            app,
            client,
            ws,
            ("handbook.md", HANDBOOK, "text/markdown"),
            ("invoice.txt", INVOICE, "text/plain"),
        )
        events = await ask(
            client,
            ws,
            await new_thread(client, ws),
            "Compare the payment amount and the leave terms",
            filters={"document_ids": list(docs.values())},
        )
    message = done_message(events)
    assert message["route"] == "compare"
    assert sorted(message["route_details"]["documents"]) == ["handbook", "invoice"]
    prompt = llm.prompts[-1]
    assert 'document="handbook"' in prompt and 'document="invoice"' in prompt


async def test_compare_works_when_no_passage_matches_the_question(
    app: FastAPI, llm: ScriptedLLM
) -> None:
    """ "Compare A and B" names documents, not content: every passage scores zero."""
    llm.route = "compare"
    async with make_client(app) as client:
        ws = await sign_in(client, "compare-broad@example.com")
        docs = await upload(
            app,
            client,
            ws,
            ("handbook.md", HANDBOOK, "text/markdown"),
            ("invoice.txt", INVOICE, "text/plain"),
        )
        events = await ask(
            client,
            ws,
            await new_thread(client, ws),
            "Compare zzfirst versus zzsecond",
            filters={"document_ids": list(docs.values())},
        )
    message = done_message(events)
    assert message["route"] == "compare" and not message["not_found"]
    assert sorted(message["route_details"]["documents_with_matches"]) == ["handbook", "invoice"]


async def test_table_route_computes_instead_of_guessing(app: FastAPI, llm: ScriptedLLM) -> None:
    pytest.importorskip("pandas", exc_type=ImportError)
    llm.route = "table"
    llm.table_query = {
        "table": 1,
        "filters": [{"column": "Region", "op": "==", "value": "North"}],
        "aggregate": {"op": "sum", "column": "Revenue"},
    }
    async with make_client(app) as client:
        ws = await sign_in(client, "table@example.com")
        await upload(app, client, ws, ("sales.md", SALES, "text/markdown"))
        events = await ask(
            client,
            ws,
            await new_thread(client, ws),
            "Total revenue for the North region by quarter",
        )
    message = done_message(events)
    assert message["route"] == "table"
    assert message["route_details"]["table_query"]["aggregate"] == {
        "op": "sum",
        "column": "Revenue",
    }
    prompt = llm.prompts[-1]
    assert 'section="Computed result"' in prompt
    assert "| sum_Revenue |" in prompt and "| 2,700 |" in prompt


async def test_table_route_without_tables_falls_back(app: FastAPI, llm: ScriptedLLM) -> None:
    llm.route = "table"
    async with make_client(app) as client:
        ws = await sign_in(client, "notable@example.com")
        await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown"))
        events = await ask(
            client, ws, await new_thread(client, ws), "How many days of paid leave in total?"
        )
    message = done_message(events)
    assert message["route"] == "rag"
    assert message["route_details"]["fallback_from"] == "table"


async def test_multi_hop_answers_sub_questions_then_synthesises(
    app: FastAPI, llm: ScriptedLLM
) -> None:
    llm.route = "multi_hop"
    llm.sub_questions = [
        "How many days of paid leave do employees receive?",
        "Who should security incidents be reported to?",
    ]
    async with make_client(app) as client:
        ws = await sign_in(client, "hops@example.com")
        await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown"))
        events = await ask(
            client, ws, await new_thread(client, ws), "Leave days and who handles incidents?"
        )
    message = done_message(events)
    assert message["route"] == "multi_hop"
    assert message["route_details"]["sub_questions"] == llm.sub_questions
    final = llm.prompts[-1]
    assert "<notes>" in final and "Sub-question 2:" in final


async def test_language_cannot_be_set_anywhere(app: FastAPI) -> None:
    """There is no language setting: any language is answered in kind."""
    async with make_client(app) as client:
        ws = await sign_in(client, "lang@example.com")
        await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown"))
        assert "preferred_language" not in (await client.get("/api/v1/auth/me")).json()
        events = await ask(
            client, ws, await new_thread(client, ws), "Combien de paid leave dans le contrat ?"
        )
        assert done_message(events)["language"] == "fr"


async def test_insights_overview_and_study_aids(app: FastAPI) -> None:
    async with make_client(app) as client:
        ws = await sign_in(client, "insights@example.com")
        docs = await upload(app, client, ws, ("handbook.md", HANDBOOK, "text/markdown"))
        base = f"/api/v1/workspaces/{ws}/documents/{docs['handbook']}/insights"

        listing = (await client.get(base)).json()
        assert listing["items"] == [] and listing["generating"] is True

        overview = await client.post(f"{base}/summary")
        assert overview.status_code == 200, overview.text
        kinds = {i["kind"] for i in overview.json()["items"]}
        assert kinds == {"summary", "topics", "entities", "suggested_questions"}

        cards = await client.post(f"{base}/flashcards")
        assert cards.status_code == 200
        stored = {i["kind"]: i["content"] for i in cards.json()["items"]}
        assert stored["flashcards"]["cards"][0]["back"] == "Twenty days."

        # Regenerating replaces, never duplicates.
        await client.post(f"{base}/flashcards")
        again = (await client.get(base)).json()["items"]
        assert sum(1 for i in again if i["kind"] == "flashcards") == 1

    async with make_client(app) as outsider:
        await sign_in(outsider, "outsider@example.com")
        assert (await outsider.get(base)).status_code == 404


async def test_voice_transcription(app: FastAPI) -> None:
    async with make_client(app) as client:
        await sign_in(client, "voice@example.com")
        ok = await client.post(
            "/api/v1/voice/transcribe",
            files={"audio": ("q.webm", b"\x1aE\xdf\xa3fake", "audio/webm")},
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["text"].startswith("How many days")
        assert app.state.transcriber.received[-1] == 8

        wrong = await client.post(
            "/api/v1/voice/transcribe", files={"audio": ("a.txt", b"hello", "text/plain")}
        )
        assert wrong.status_code == 400

        app.state.transcriber = None
        off = await client.post(
            "/api/v1/voice/transcribe", files={"audio": ("q.webm", b"x", "audio/webm")}
        )
        assert off.status_code == 503
