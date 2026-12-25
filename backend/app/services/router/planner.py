"""Answer strategies: each route gathers sources and builds the final prompt.

The planner does everything *before* the streamed answer: retrieval, map steps,
sub-answers, table computation. :class:`~app.services.chat.ChatService` then
streams the final generation, maps citations and checks groundedness the same way
for every route.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from pydantic import ValidationError

from app.db.models import ChunkType
from app.db.session import Database
from app.repositories.chunks import ChunkRow, ChunkSearchRepository, DocumentRef
from app.services.embeddings.base import EmbeddingProvider
from app.services.generation.prompts import (
    COMPARE_TASK,
    MULTI_HOP_TASK,
    SUMMARY_TASK,
    TABLE_TASK,
    answer_messages,
    decompose_messages,
    map_summary_messages,
    table_plan_messages,
)
from app.services.generation.usage import UsageMeter
from app.services.llm_providers.base import (
    ChatMessage,
    GenerationOptions,
    LLMError,
    LLMProvider,
    parse_json_object,
)
from app.services.reranker import Reranker
from app.services.retrieval.scope import SearchScope
from app.services.retrieval.service import (
    RetrievalConfig,
    RetrievalResult,
    RetrievalService,
    RetrievedChunk,
    Source,
)
from app.services.router.classifier import Route, RouteDecision, match_titles
from app.services.router.tables import (
    TableError,
    TableQuery,
    describe,
    execute,
    frame_to_markdown,
    table_from_chunk,
    to_frame,
)
from app.services.tokenization import ApproximateTokenizer

logger = logging.getLogger(__name__)

_JSON = GenerationOptions(temperature=0.0, max_output_tokens=500, json_mode=True)
_MAP_CONCURRENCY = 4
_MAX_TABLES = 5


@dataclass(frozen=True, slots=True)
class PlannerLimits:
    """Route knobs (from settings)."""

    summary_batch_tokens: int = 6000
    summary_max_batches: int = 12
    compare_max_documents: int = 4
    compare_chunks_per_document: int = 3
    max_sub_questions: int = 3
    temperature: float = 0.1


@dataclass(slots=True)
class AnswerPlan:
    """Sources and the prompt for the final, streamed generation."""

    route: Route
    sources: list[Source]
    messages: list[ChatMessage]
    found: bool
    excerpts: list[str] = field(default_factory=list)  # for "try asking" suggestions
    top_score: float | None = None
    retrieval_ms: int = 0
    rerank_ms: int = 0
    check_groundedness: bool = True
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def num_chunks(self) -> int:
        """Child chunks behind the sources."""
        return sum(len(s.chunks) for s in self.sources)


def renumber(sources: Sequence[Source]) -> list[Source]:
    """Give sources consecutive citation numbers (1..n) in their current order."""
    for i, source in enumerate(sources, start=1):
        source.index = i
    return list(sources)


def merge_sources(groups: Sequence[Sequence[Source]]) -> list[Source]:
    """Concatenate source lists, dropping repeats of the same passage."""
    seen: set[uuid.UUID] = set()
    merged: list[Source] = []
    for group in groups:
        for source in group:
            key = source.primary.id
            if key not in seen:
                seen.add(key)
                merged.append(source)
    return renumber(merged)


def batch_sections(sections: Sequence[ChunkRow], max_tokens: int) -> list[list[ChunkRow]]:
    """Consecutive sections grouped so each batch stays under ``max_tokens``."""
    tokenizer = ApproximateTokenizer()
    batches: list[list[ChunkRow]] = []
    current: list[ChunkRow] = []
    used = 0
    for section in sections:
        cost = tokenizer.count(section.content)
        if current and used + cost > max_tokens:
            batches.append(current)
            current, used = [], 0
        current.append(section)
        used += cost
    if current:
        batches.append(current)
    return batches


def sample_evenly(items: Sequence[Any], limit: int) -> list[Any]:
    """At most ``limit`` items spread across the sequence (first and last kept)."""
    if len(items) <= limit:
        return list(items)
    if limit == 1:
        return [items[0]]
    step = (len(items) - 1) / (limit - 1)
    return [items[round(i * step)] for i in range(limit)]


def _source(index: int, rows: Sequence[ChunkRow], context: str, heading: list[str]) -> Source:
    first = rows[0]
    return Source(
        index=index,
        document_id=first.document_id,
        document_title=first.document_title,
        file_type=first.file_type,
        heading_path=heading,
        context=context,
        chunks=[RetrievedChunk(first, 1.0)],
    )


class AnswerPlanner:
    """Runs the pre-generation part of each route."""

    def __init__(
        self,
        database: Database,
        llm: LLMProvider,
        meter: UsageMeter,
        embedder: EmbeddingProvider,
        reranker: Reranker | None,
        config: RetrievalConfig,
        limits: PlannerLimits,
    ) -> None:
        self._db = database
        self._llm = llm
        self._meter = meter
        self._embedder = embedder
        self._reranker = reranker
        self._config = config
        self._limits = limits

    # -- shared helpers ---------------------------------------------------------
    async def retrieve(
        self,
        query: str,
        scope: SearchScope,
        *,
        extra: Sequence[str] = (),
        config: RetrievalConfig | None = None,
    ) -> RetrievalResult:
        """Hybrid retrieval in a short-lived session."""
        async with self._db.session() as session:
            service = RetrievalService(
                session, self._embedder, self._reranker, config or self._config
            )
            return await service.retrieve(query, scope, extra_queries=extra)

    async def list_documents(self, scope: SearchScope) -> list[DocumentRef]:
        """Readable documents in scope (titles feed the router)."""
        async with self._db.session() as session:
            return await ChunkSearchRepository(session).list_documents(scope)

    async def _complete_text(self, messages: list[ChatMessage], max_tokens: int) -> str:
        options = GenerationOptions(
            temperature=self._limits.temperature, max_output_tokens=max_tokens
        )
        completion = await self._llm.complete(messages, options)
        self._meter.add(completion.usage)
        return completion.text.strip()

    async def _complete_json(self, messages: list[ChatMessage]) -> dict[str, Any] | None:
        try:
            completion = await self._llm.complete(messages, _JSON)
        except LLMError:
            logger.warning("planner JSON call failed", exc_info=True)
            return None
        self._meter.add(completion.usage)
        try:
            return parse_json_object(completion.text)
        except ValueError:
            return None

    async def _target_documents(
        self,
        decision: RouteDecision,
        question: str,
        scope: SearchScope,
        documents: Sequence[DocumentRef],
        limit: int,
    ) -> tuple[list[DocumentRef], RetrievalResult | None]:
        """Documents a summary/comparison is about.

        Preference: the user's document filter, titles the router recognised, titles
        quoted in the question, then the documents retrieval ranks highest.
        """
        by_id = {d.id: d for d in documents}
        by_title = {d.title: d for d in documents}
        if scope.document_ids:
            chosen = [by_id[i] for i in scope.document_ids if i in by_id]
            if chosen:
                return chosen[:limit], None
        named = decision.documents or match_titles(question, list(by_title))
        chosen = [by_title[t] for t in named if t in by_title]
        if len(chosen) >= (2 if decision.route is Route.COMPARE else 1):
            return chosen[:limit], None
        retrieval = await self.retrieve(question, scope)
        ranked: list[DocumentRef] = list(chosen)
        for candidate in retrieval.candidates:
            ref = by_id.get(candidate.row.document_id)
            if ref is not None and ref not in ranked:
                ranked.append(ref)
        return ranked[:limit], retrieval

    # -- entry point --------------------------------------------------------------
    async def plan(
        self,
        decision: RouteDecision,
        question: str,
        scope: SearchScope,
        *,
        variants: Sequence[str] = (),
    ) -> AnswerPlan:
        """Gather sources for ``decision.route`` (falling back to RAG when it cannot apply)."""
        if decision.route is Route.SUMMARY:
            plan = await self._summary(decision, question, scope)
        elif decision.route is Route.COMPARE:
            plan = await self._compare(decision, question, scope)
        elif decision.route is Route.TABLE:
            plan = await self._table(question, scope, variants)
        elif decision.route is Route.MULTI_HOP:
            plan = await self._multi_hop(decision, question, scope)
        else:
            plan = None
        if plan is None:
            plan = await self._rag(question, scope, variants)
            if decision.route is not Route.RAG:
                plan.details["fallback_from"] = decision.route.value
        plan.details.setdefault("router", decision.source)
        return plan

    # -- routes -----------------------------------------------------------------
    async def _rag(self, question: str, scope: SearchScope, variants: Sequence[str]) -> AnswerPlan:
        result = await self.retrieve(question, scope, extra=variants)
        return AnswerPlan(
            route=Route.RAG,
            sources=result.sources,
            messages=answer_messages(question, result.sources),
            found=result.found,
            excerpts=[c.passage for c in result.candidates[:5]],
            top_score=result.top_score,
            retrieval_ms=result.retrieval_ms,
            rerank_ms=result.rerank_ms,
        )

    async def _summary(
        self, decision: RouteDecision, question: str, scope: SearchScope
    ) -> AnswerPlan | None:
        documents = await self.list_documents(scope)
        targets, retrieval = await self._target_documents(
            decision, question, scope, documents, limit=3
        )
        if not targets:
            return None
        batches: list[list[ChunkRow]] = []
        async with self._db.session() as session:
            repo = ChunkSearchRepository(session)
            for doc in targets:
                sections = await repo.load_document_sections(doc.id, scope)
                batches.extend(batch_sections(sections, self._limits.summary_batch_tokens))
        if not batches:
            return None
        batches = sample_evenly(batches, self._limits.summary_max_batches)

        def heading(rows: Sequence[ChunkRow], part: int) -> list[str]:
            return rows[0].heading_path or [f"Part {part}"]

        direct = len(batches) <= len(targets)  # each document fits in one batch
        if direct:
            sources = [
                _source(i, rows, "\n\n".join(r.content for r in rows), heading(rows, i))
                for i, rows in enumerate(batches, start=1)
            ]
        else:
            semaphore = asyncio.Semaphore(_MAP_CONCURRENCY)

            async def summarise(rows: list[ChunkRow]) -> str:
                async with semaphore:
                    text = "\n\n".join(r.content for r in rows)
                    return await self._complete_text(
                        map_summary_messages(rows[0].document_title, text), 700
                    )

            partials = await asyncio.gather(*(summarise(rows) for rows in batches))
            sources = [
                _source(i, rows, partial, heading(rows, i))
                for i, (rows, partial) in enumerate(zip(batches, partials, strict=True), start=1)
            ]
        return AnswerPlan(
            route=Route.SUMMARY,
            sources=sources,
            messages=answer_messages(question, sources, task=SUMMARY_TASK),
            found=True,
            retrieval_ms=retrieval.retrieval_ms if retrieval else 0,
            rerank_ms=retrieval.rerank_ms if retrieval else 0,
            # Map-step summaries are model text: judging against them adds little.
            check_groundedness=direct,
            details={
                "documents": [d.title for d in targets],
                "strategy": "direct" if direct else "map_reduce",
                "parts": len(batches),
            },
        )

    async def _compare(
        self, decision: RouteDecision, question: str, scope: SearchScope
    ) -> AnswerPlan | None:
        documents = await self.list_documents(scope)
        targets, _ = await self._target_documents(
            decision, question, scope, documents, limit=self._limits.compare_max_documents
        )
        if len(targets) < 2:
            return None
        # No confidence gate per document: "compare A and B" matches no single passage
        # well, and the documents are already chosen. Each side contributes its best
        # passages; the prompt still answers "not found" when they don't help.
        per_doc = replace(
            self._config,
            top_k=self._limits.compare_chunks_per_document,
            min_score=0.0,
            min_similarity=0.0,
        )
        results = await asyncio.gather(
            *(
                self.retrieve(question, replace(scope, document_ids=(doc.id,)), config=per_doc)
                for doc in targets
            )
        )
        sources = merge_sources([r.sources for r in results])
        covered = [d.title for d, r in zip(targets, results, strict=True) if r.sources]
        return AnswerPlan(
            route=Route.COMPARE,
            sources=sources,
            messages=answer_messages(question, sources, task=COMPARE_TASK),
            found=bool(sources),
            excerpts=[c.passage for r in results for c in r.candidates[:2]],
            top_score=max((r.top_score for r in results if r.top_score is not None), default=None),
            retrieval_ms=max(r.retrieval_ms for r in results),
            rerank_ms=max(r.rerank_ms for r in results),
            details={"documents": [d.title for d in targets], "documents_with_matches": covered},
        )

    async def _table(
        self, question: str, scope: SearchScope, variants: Sequence[str]
    ) -> AnswerPlan | None:
        retrieval = await self.retrieve(question, scope, extra=variants)
        table_ids = [c.row.id for c in retrieval.candidates if c.row.chunk_type is ChunkType.TABLE][
            :_MAX_TABLES
        ]
        if not table_ids:
            return None
        async with self._db.session() as session:
            rows = await ChunkSearchRepository(session).load_tables(scope, table_ids)
        order = {chunk_id: i for i, chunk_id in enumerate(table_ids)}
        rows.sort(key=lambda r: order.get(r.id, len(order)))

        parsed = []
        for row in rows:
            table = table_from_chunk(row.content, row.meta)
            if table is not None and table.header:
                frame = to_frame(table)
                parsed.append((row, table, frame))
        if not parsed:
            return None

        descriptions = [
            f"Document: {row.document_title}\n{describe(table, frame)}"
            for row, table, frame in parsed
        ]
        error: str | None = None
        for _attempt in range(2):
            data = await self._complete_json(table_plan_messages(question, descriptions, error))
            if data is None:
                return None
            try:
                query = TableQuery.model_validate(data)
                if query.table > len(parsed):
                    raise TableError(f"There are only {len(parsed)} tables.")
                row, _table, frame = parsed[query.table - 1]
                result = execute(frame, query)
                break
            except (ValidationError, TableError) as exc:
                error = str(exc)[:500]
        else:
            logger.info("table query failed twice; answering from text", extra={"error": error})
            return None

        table_source = _source(1, [row], row.content, row.heading_path or ["Table"])
        computed = _source(
            2,
            [row],
            "Computed from source [1] with this query:\n"
            f"{query.model_dump_json(exclude_defaults=True)}"
            f"\n\nResult:\n{frame_to_markdown(result)}",
            ["Computed result"],
        )
        # The computed result shares the table's chunk, so it is added explicitly
        # rather than through merge_sources (which de-duplicates by chunk).
        others = [s for s in retrieval.sources if s.primary.id != row.id]
        sources = renumber([table_source, computed, *others])
        return AnswerPlan(
            route=Route.TABLE,
            sources=sources,
            messages=answer_messages(question, sources, task=TABLE_TASK),
            found=True,
            top_score=retrieval.top_score,
            retrieval_ms=retrieval.retrieval_ms,
            rerank_ms=retrieval.rerank_ms,
            details={
                "table_query": json.loads(query.model_dump_json(exclude_defaults=True)),
                "result_rows": len(result),
                "table_document": row.document_title,
            },
        )

    async def _multi_hop(
        self, decision: RouteDecision, question: str, scope: SearchScope
    ) -> AnswerPlan | None:
        subs = list(decision.sub_questions)
        if len(subs) < 2:
            data = await self._complete_json(
                decompose_messages(question, self._limits.max_sub_questions)
            )
            raw = data.get("sub_questions") if data else None
            subs = (
                [s.strip() for s in raw if isinstance(s, str) and s.strip()]
                if isinstance(raw, list)
                else []
            )
        subs = subs[: self._limits.max_sub_questions]
        if len(subs) < 2:
            return None

        per_sub = replace(self._config, top_k=max(2, self._config.top_k // 2))
        results = await asyncio.gather(*(self.retrieve(s, scope, config=per_sub) for s in subs))
        sources = merge_sources([r.sources for r in results])
        if not sources:
            return AnswerPlan(
                route=Route.MULTI_HOP,
                sources=[],
                messages=[],
                found=False,
                excerpts=[c.passage for r in results for c in r.candidates[:2]],
                details={"sub_questions": subs},
            )
        by_chunk = {s.primary.id: s for s in sources}

        async def finding(sub: str, result: RetrievalResult) -> str:
            own = [by_chunk[s.primary.id] for s in result.sources if s.primary.id in by_chunk]
            if not own:
                return "Not found in the documents."
            return await self._complete_text(answer_messages(sub, own), 400)

        findings = await asyncio.gather(
            *(finding(s, r) for s, r in zip(subs, results, strict=True))
        )
        notes = "\n\n".join(
            f"Sub-question {i}: {sub}\nFinding: {text}"
            for i, (sub, text) in enumerate(zip(subs, findings, strict=True), start=1)
        )
        return AnswerPlan(
            route=Route.MULTI_HOP,
            sources=sources,
            messages=answer_messages(question, sources, task=MULTI_HOP_TASK, notes=notes),
            found=True,
            top_score=max((r.top_score for r in results if r.top_score is not None), default=None),
            retrieval_ms=sum(r.retrieval_ms for r in results),
            rerank_ms=sum(r.rerank_ms for r in results),
            details={"sub_questions": subs},
        )
