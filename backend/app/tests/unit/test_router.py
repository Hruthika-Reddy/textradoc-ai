"""Query routing: heuristics, LLM classification and planner helpers."""

from __future__ import annotations

import uuid

import pytest

from app.db.models import ChunkType, FileType
from app.repositories.chunks import ChunkRow
from app.services.generation.usage import UsageMeter
from app.services.llm_providers.fallback import FallbackLLM
from app.services.retrieval.service import RetrievedChunk, Source
from app.services.router.classifier import QueryRouter, Route, heuristic_route, match_titles
from app.services.router.planner import batch_sections, merge_sources, sample_evenly
from app.tests.fakes import ScriptedLLM


@pytest.mark.parametrize(
    ("question", "route"),
    [
        ("Summarize the employee handbook", Route.SUMMARY),
        ("Give me an overview of the report", Route.SUMMARY),
        ("Compare the 2023 and 2024 contracts", Route.COMPARE),
        ("What is the difference between plan A vs plan B?", Route.COMPARE),
        ("What is the total revenue in Q2?", Route.TABLE),
        ("Which region has the highest sales?", Route.TABLE),
        ("Who signed the contract? When does it expire?", Route.MULTI_HOP),
        ("How many days of paid leave do I get?", Route.RAG),
        ("इस रिपोर्ट का सारांश दीजिए", Route.SUMMARY),
        ("రెండు ఒప్పందాలను పోల్చండి", Route.COMPARE),
        ("ಒಟ್ಟು ಮೊತ್ತ ಎಷ್ಟು?", Route.TABLE),
    ],
)
def test_heuristic_route(question: str, route: Route) -> None:
    assert heuristic_route(question).route is route


async def test_llm_classification_maps_titles() -> None:
    llm = ScriptedLLM(route="compare", route_documents=["Report 2023", "unknown.pdf"])
    router = QueryRouter(FallbackLLM([llm]), UsageMeter())
    decision = await router.classify("compare them", ["Report 2023", "Report 2024"])
    assert decision.route is Route.COMPARE
    assert decision.documents == ["Report 2023"]  # unknown titles dropped
    assert decision.source == "llm"


async def test_multi_hop_without_sub_questions_becomes_rag() -> None:
    router = QueryRouter(FallbackLLM([ScriptedLLM(route="multi_hop")]), UsageMeter())
    assert (await router.classify("who and when?", [])).route is Route.RAG


async def test_llm_failure_falls_back_to_heuristics() -> None:
    router = QueryRouter(FallbackLLM([ScriptedLLM(fail=True)]), UsageMeter())
    decision = await router.classify("Summarise the handbook", [])
    assert decision.route is Route.SUMMARY and decision.source == "heuristic"


def test_match_titles_prefers_longest() -> None:
    assert match_titles(
        "Summarise the Annual Report 2024 please", ["Report", "Annual Report 2024"]
    ) == [
        "Annual Report 2024",
        "Report",
    ]


def _row(text: str, doc: uuid.UUID | None = None) -> ChunkRow:
    return ChunkRow(
        id=uuid.uuid4(),
        document_id=doc or uuid.uuid4(),
        document_title="Doc",
        file_type=FileType.PDF,
        parent_id=None,
        chunk_type=ChunkType.TEXT,
        content=text,
        heading_path=[],
        page_start=1,
        page_end=1,
        bboxes=[],
    )


def test_batch_sections_respects_budget() -> None:
    sections = [_row("word " * 100) for _ in range(5)]
    batches = batch_sections(sections, max_tokens=250)
    assert [len(b) for b in batches] == [2, 2, 1]
    assert batch_sections([], 100) == []


def test_sample_evenly_keeps_ends() -> None:
    assert sample_evenly(list(range(10)), 3) == [0, 4, 9]  # round(4.5) == 4 (banker's)
    assert sample_evenly([1, 2], 5) == [1, 2]


def test_merge_sources_dedupes_and_renumbers() -> None:
    a, b = _row("a"), _row("b")

    def source(row: ChunkRow, index: int) -> Source:
        return Source(
            index, row.document_id, "Doc", FileType.PDF, [], row.content, [RetrievedChunk(row, 0.9)]
        )

    merged = merge_sources([[source(a, 1), source(b, 2)], [source(a, 1)]])
    assert [s.primary.id for s in merged] == [a.id, b.id]
    assert [s.index for s in merged] == [1, 2]
