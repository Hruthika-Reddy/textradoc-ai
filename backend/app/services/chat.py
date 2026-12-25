"""Chat threads and grounded question answering.

``ask`` is split in two so errors surface correctly:

* :meth:`ChatService.prepare_ask` runs inside the request (access checks, saving the
  question). Problems here are ordinary HTTP errors.
* :meth:`ChatService.answer` is the streamed part. It owns its own database
  sessions, because it outlives the request handler, and reports failures as an
  ``error`` event since the HTTP status has already been sent.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import BadRequestError, NotFoundError, ServiceUnavailableError
from app.db.base import utcnow
from app.db.models import (
    ChatThread,
    Feedback,
    Message,
    MessageRole,
    QueryLog,
    QueryStatus,
    User,
    WorkspaceRole,
)
from app.db.session import Database
from app.repositories.chat import ChatRepository
from app.repositories.documents import DocumentRepository
from app.schemas.chat import AskRequest, MessageRead, SearchFilters
from app.services.access import WorkspaceAccess
from app.services.answer_cache import AnswerCache, CachedAnswer, CacheHit, namespace, replay_chunks
from app.services.chat_export import export_filename, thread_markdown
from app.services.embeddings.base import EmbeddingProvider
from app.services.generation.citations import map_citations
from app.services.generation.groundedness import GroundednessChecker, GroundednessReport
from app.services.generation.prompts import NOT_FOUND_MESSAGE
from app.services.generation.query_understanding import QueryUnderstanding
from app.services.generation.usage import UsageMeter
from app.services.language import UNDETERMINED, detect_language
from app.services.llm_providers.base import ChatMessage, GenerationOptions, LLMError
from app.services.llm_providers.fallback import FallbackLLM
from app.services.reranker import Reranker
from app.services.retrieval.scope import SearchScope
from app.services.retrieval.service import RetrievalConfig, RetrievalResult, RetrievalService
from app.services.router.classifier import QueryRouter, Route, RouteDecision
from app.services.router.planner import AnswerPlanner, PlannerLimits

logger = logging.getLogger(__name__)

DEFAULT_TITLE = "New chat"
# Answers below this groundedness are not worth replaying to the next person.
CACHE_MIN_GROUNDEDNESS = 0.8
SSEEvent = dict[str, str]


def _event(name: str, payload: dict[str, Any]) -> SSEEvent:
    return {"event": name, "data": json.dumps(payload, ensure_ascii=False, default=str)}


def _ms(start: float) -> int:
    return int((time.perf_counter() - start) * 1000)


def build_scope(workspace_id: uuid.UUID, user: User, filters: SearchFilters) -> SearchScope:
    """Access + metadata scope for a search."""
    return SearchScope(
        workspace_id=workspace_id,
        user_id=user.id,
        document_ids=tuple(filters.document_ids),
        file_types=tuple(filters.file_types),
        uploaded_from=filters.uploaded_from,
        uploaded_to=filters.uploaded_to,
    )


@dataclass(frozen=True, slots=True)
class AskContext:
    """Everything the streamed answer needs, validated within the request."""

    workspace_id: uuid.UUID
    thread_id: uuid.UUID
    user_id: uuid.UUID
    user_message_id: uuid.UUID
    question: str
    history: list[ChatMessage]
    scope: SearchScope
    multi_query: bool


@dataclass(slots=True)
class _Timings:
    rewrite_ms: int = 0
    retrieval_ms: int = 0
    rerank_ms: int = 0
    generation_ms: int = 0


class ChatService:
    """Threads, history and answers, all scoped to a workspace the user belongs to."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        database: Database,
        llm: FallbackLLM,
        embedder: EmbeddingProvider,
        reranker: Reranker | None,
        answer_cache: AnswerCache | None = None,
    ) -> None:
        self._session = session
        self._cache = answer_cache if answer_cache is not None and answer_cache.enabled else None
        self._settings = settings
        self._database = database
        self._llm = llm
        self._embedder = embedder
        self._reranker = reranker
        self._repo = ChatRepository(session)
        self._access = WorkspaceAccess(session)

    # -- threads ----------------------------------------------------------------
    async def create_thread(
        self, workspace_id: uuid.UUID, user: User, title: str | None
    ) -> ChatThread:
        """New empty thread."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        thread = ChatThread(
            workspace_id=workspace_id, user_id=user.id, title=title or DEFAULT_TITLE
        )
        self._repo.add(thread)
        await self._session.commit()
        return thread

    async def list_threads(
        self, workspace_id: uuid.UUID, user: User, *, search: str | None, limit: int, offset: int
    ) -> tuple[list[ChatThread], int]:
        """The user's threads in the workspace, most recent first."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        return await self._repo.list_threads(
            workspace_id,
            user.id,
            search=search.strip() if search and search.strip() else None,
            limit=limit,
            offset=offset,
        )

    async def get_thread(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User
    ) -> ChatThread:
        """One of the user's threads, or ``NotFoundError``."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        thread = await self._repo.get_thread(workspace_id, thread_id, user.id)
        if thread is None:
            raise NotFoundError("Chat not found.")
        return thread

    async def rename_thread(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User, title: str
    ) -> ChatThread:
        """Change the title."""
        thread = await self.get_thread(workspace_id, thread_id, user)
        thread.title = title
        await self._session.commit()
        return thread

    async def delete_thread(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User
    ) -> None:
        """Soft delete (messages stay for evaluation and audit)."""
        thread = await self.get_thread(workspace_id, thread_id, user)
        thread.deleted_at = utcnow()
        await self._session.commit()

    async def list_messages(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User, *, limit: int, offset: int
    ) -> tuple[list[Message], int, dict[uuid.UUID, Feedback]]:
        """History, oldest first, with the user's ratings by message id."""
        thread = await self.get_thread(workspace_id, thread_id, user)
        items, total = await self._repo.list_messages(thread.id, limit=limit, offset=offset)
        ratings = await self._repo.feedback_for([m.id for m in items], user.id)
        return items, total, ratings

    async def export_markdown(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User
    ) -> tuple[str, str]:
        """The thread as Markdown, and a download file name."""
        thread = await self.get_thread(workspace_id, thread_id, user)
        messages = await self._repo.all_messages(thread.id)
        body = thread_markdown(thread.title, messages, exported_at=utcnow())
        return body, export_filename(thread.title)

    # -- feedback ---------------------------------------------------------------------
    async def _assistant_message(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, message_id: uuid.UUID, user: User
    ) -> Message:
        thread = await self.get_thread(workspace_id, thread_id, user)
        message = await self._repo.get_message(thread.id, message_id)
        if message is None:
            raise NotFoundError("Message not found.")
        if message.role is not MessageRole.ASSISTANT:
            raise BadRequestError("Only answers can be rated.")
        return message

    async def set_feedback(
        self,
        workspace_id: uuid.UUID,
        thread_id: uuid.UUID,
        message_id: uuid.UUID,
        user: User,
        *,
        rating: int,
        comment: str | None,
    ) -> Feedback:
        """Rate an answer (replaces an earlier rating). Stored for evaluation."""
        message = await self._assistant_message(workspace_id, thread_id, message_id, user)
        feedback = await self._repo.upsert_feedback(message.id, user.id, rating, comment or None)
        await self._session.commit()
        return feedback

    async def clear_feedback(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, message_id: uuid.UUID, user: User
    ) -> None:
        """Withdraw a rating."""
        message = await self._assistant_message(workspace_id, thread_id, message_id, user)
        if not await self._repo.delete_feedback(message.id, user.id):
            raise NotFoundError("You have not rated this answer.")
        await self._session.commit()

    # -- search -----------------------------------------------------------------
    def _retrieval(self, session: AsyncSession) -> RetrievalService:
        return RetrievalService(
            session,
            self._embedder,
            self._reranker,
            RetrievalConfig.from_settings(self._settings),
        )

    async def search(
        self, workspace_id: uuid.UUID, user: User, query: str, filters: SearchFilters
    ) -> RetrievalResult:
        """Retrieval only: re-ranked chunks with the confidence verdict."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        return await self._retrieval(self._session).retrieve(
            query, build_scope(workspace_id, user, filters)
        )

    # -- ask --------------------------------------------------------------------
    async def prepare_ask(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user: User, request: AskRequest
    ) -> AskContext:
        """Validate, then save the question so it is in the history even if answering fails.

        Raises:
            NotFoundError: unknown thread or workspace.
            ServiceUnavailableError: no language model is configured.
        """
        thread = await self.get_thread(workspace_id, thread_id, user)
        if not self._llm.providers:
            raise ServiceUnavailableError(
                "No language model is configured. Set GEMINI_API_KEY (or OPENAI_API_KEY, "
                "or add ollama to LLM_PROVIDERS) and restart the API."
            )
        turns = self._settings.chat_history_turns * 2
        history = [
            ChatMessage("user" if m.role is MessageRole.USER else "assistant", m.content)
            for m in await self._repo.recent_messages(thread.id, limit=turns)
            if m.role in (MessageRole.USER, MessageRole.ASSISTANT)
        ]
        language = detect_language(request.question)
        message = Message(
            thread_id=thread.id,
            role=MessageRole.USER,
            content=request.question,
            language=None if language == UNDETERMINED else language,
        )
        self._repo.add(message)
        if not history and thread.title == DEFAULT_TITLE:
            thread.title = request.question[:80]
        thread.last_message_at = utcnow()
        await self._session.commit()
        return AskContext(
            workspace_id=workspace_id,
            thread_id=thread.id,
            user_id=user.id,
            user_message_id=message.id,
            question=request.question,
            history=history,
            scope=build_scope(workspace_id, user, request.filters),
            multi_query=(
                request.multi_query
                if request.multi_query is not None
                else self._settings.multi_query_enabled
            ),
        )

    def _planner(self, meter: UsageMeter) -> AnswerPlanner:
        s = self._settings
        return AnswerPlanner(
            self._database,
            self._llm,
            meter,
            self._embedder,
            self._reranker,
            RetrievalConfig.from_settings(s),
            PlannerLimits(
                summary_batch_tokens=s.summary_map_batch_tokens,
                summary_max_batches=s.summary_max_batches,
                compare_max_documents=s.compare_max_documents,
                compare_chunks_per_document=s.compare_chunks_per_document,
                max_sub_questions=s.multi_hop_max_sub_questions,
                temperature=s.llm_temperature,
            ),
        )

    async def _route(
        self, planner: AnswerPlanner, meter: UsageMeter, question: str, scope: SearchScope
    ) -> RouteDecision:
        if not self._settings.router_enabled:
            return RouteDecision(Route.RAG, source="default")
        titles = [d.title for d in await planner.list_documents(scope)]
        router = QueryRouter(
            self._llm, meter, max_sub_questions=self._settings.multi_hop_max_sub_questions
        )
        return await router.classify(question, titles)

    async def answer(self, ctx: AskContext) -> AsyncIterator[SSEEvent]:
        """Stream the answer as SSE events.

        Events: ``status`` {stage}, ``start`` {standalone question, route, language},
        ``token`` {text}, ``citations`` {citations}, ``done`` {message}, or
        ``error`` {code, message}.
        """
        started = time.perf_counter()
        meter = UsageMeter()
        timings = _Timings()
        log = QueryLog(
            user_id=ctx.user_id,
            workspace_id=ctx.workspace_id,
            thread_id=ctx.thread_id,
            query=ctx.question,
            route=Route.RAG.value,
            status=QueryStatus.ERROR,
        )
        try:
            understanding = QueryUnderstanding(self._llm, meter)
            planner = self._planner(meter)
            yield _event("status", {"stage": "understanding"})
            step = time.perf_counter()
            standalone = await understanding.rewrite(ctx.question, ctx.history)
            language = detect_language(ctx.question)  # the reply follows the question
            log.rewritten_query = standalone if standalone != ctx.question else None
            log.language = None if language == UNDETERMINED else language

            cache_key, cache_vector = await self._cache_probe(ctx.scope, standalone, language)
            hit = (
                await self._cache.lookup(cache_key, cache_vector)
                if self._cache is not None and cache_key and cache_vector
                else None
            )
            if hit is not None:
                timings.rewrite_ms = _ms(step)
                async for event in self._replay(ctx, log, meter, timings, started, hit, language):
                    yield event
                return

            decision = await self._route(planner, meter, standalone, ctx.scope)
            variants = (
                await understanding.expand(standalone)
                if ctx.multi_query and decision.route in (Route.RAG, Route.TABLE)
                else []
            )
            timings.rewrite_ms = _ms(step)
            log.route = decision.route.value
            yield _event(
                "start",
                {
                    "user_message_id": str(ctx.user_message_id),
                    "standalone_question": standalone,
                    "query_variants": variants,
                    "language": language,
                    "route": decision.route.value,
                    "cached": False,
                },
            )

            yield _event("status", {"stage": "retrieving", "route": decision.route.value})
            plan = await planner.plan(decision, standalone, ctx.scope, variants=variants)
            log.route = plan.route.value
            timings.retrieval_ms, timings.rerank_ms = plan.retrieval_ms, plan.rerank_ms
            log.top_rerank_score = plan.top_score
            log.num_chunks = plan.num_chunks

            step = time.perf_counter()
            report = GroundednessReport(score=None)
            citations: list[dict[str, Any]] = []
            invalid: list[int] = []
            suggestions: list[str] = []
            not_found = not plan.found
            text = ""
            if not_found:
                text = NOT_FOUND_MESSAGE
                yield _event("token", {"text": text})
            else:
                yield _event("status", {"stage": "generating"})
                parts: list[str] = []
                options = GenerationOptions(
                    temperature=self._settings.llm_temperature,
                    max_output_tokens=self._settings.llm_max_output_tokens,
                )
                async for piece in self._llm.stream(plan.messages, options):
                    if piece.text:
                        parts.append(piece.text)
                        yield _event("token", {"text": piece.text})
                    if piece.usage is not None:
                        meter.add(piece.usage, answer=True)
                text = "".join(parts).strip()
                # The model may still decide the sources do not answer the question.
                not_found = text.startswith(NOT_FOUND_MESSAGE[:20]) or not text
                if not not_found:
                    mapped = map_citations(text, plan.sources)
                    citations, invalid = mapped.citations, mapped.invalid
                    yield _event("citations", {"citations": citations})
                    if self._settings.groundedness_check_enabled and plan.check_groundedness:
                        yield _event("status", {"stage": "checking"})
                        report = await GroundednessChecker(self._llm, meter).check(
                            text, plan.sources
                        )
            if not_found:
                suggestions = await understanding.suggest(standalone, plan.excerpts)
                text = text or NOT_FOUND_MESSAGE
            timings.generation_ms = _ms(step)

            message = await self._save_answer(
                ctx,
                log,
                text=text,
                citations=citations,
                language=language,
                report=report,
                meter=meter,
                timings=timings,
                total_ms=_ms(started),
                route=plan.route,
                meta={
                    "not_found": not_found,
                    "suggestions": suggestions,
                    "unsupported_claims": report.unsupported,
                    "standalone_question": standalone,
                    "invalid_citations": invalid,
                    "top_score": plan.top_score,
                    "query_variants": variants,
                    "route_details": plan.details,
                },
            )
            yield _event("done", {"message": MessageRead.build(message).model_dump(mode="json")})
            if (
                self._cache is not None
                and cache_key
                and cache_vector
                and not not_found
                and not invalid
                and (report.score is None or report.score >= CACHE_MIN_GROUNDEDNESS)
            ):
                await self._cache.store(
                    cache_key,
                    cache_vector,
                    CachedAnswer(
                        question=standalone,
                        content=text,
                        citations=citations,
                        route=plan.route.value,
                        language=message.language,
                        groundedness_score=report.score,
                        source_message_id=str(message.id),
                        model=meter.model,
                        provider=meter.provider,
                        meta={
                            "unsupported_claims": report.unsupported,
                            "route_details": plan.details,
                        },
                    ),
                )
        except LLMError as exc:
            logger.warning("answer generation failed", extra={"error": str(exc)})
            await self._save_failure(log, meter, timings, _ms(started), str(exc))
            yield _event(
                "error",
                {
                    "code": "llm_unavailable",
                    "message": "The language model is unavailable right now. Please try again.",
                },
            )
        except Exception:
            logger.exception("answer pipeline failed")
            await self._save_failure(log, meter, timings, _ms(started), "internal error")
            yield _event(
                "error", {"code": "internal_error", "message": "Something went wrong answering."}
            )

    # -- semantic cache -------------------------------------------------------------
    async def _cache_probe(
        self, scope: SearchScope, question: str, language: str
    ) -> tuple[str | None, list[float] | None]:
        """The cache namespace and question vector, or (None, None) when caching is off."""
        if self._cache is None:
            return None, None
        try:
            async with self._database.session() as session:
                fingerprint = await DocumentRepository(session).content_fingerprint(
                    scope.workspace_id
                )
            vector = await self._embedder.embed_query(question)
        except Exception:
            logger.warning("answer cache probe failed; answering normally", exc_info=True)
            return None, None
        return namespace(scope, fingerprint, language), vector

    async def _replay(
        self,
        ctx: AskContext,
        log: QueryLog,
        meter: UsageMeter,
        timings: _Timings,
        started: float,
        hit: CacheHit,
        language: str,
    ) -> AsyncIterator[SSEEvent]:
        """Stream a cached answer and save it as this thread's reply."""
        cached = hit.answer
        try:
            route = Route(cached.route)
        except ValueError:  # stored by an older version with a since-renamed route
            route = Route.RAG
        log.route = route.value
        log.cache_hit = True
        yield _event(
            "start",
            {
                "user_message_id": str(ctx.user_message_id),
                "standalone_question": cached.question,
                "query_variants": [],
                "language": cached.language or language,
                "route": route.value,
                "cached": True,
            },
        )
        for piece in replay_chunks(cached.content):
            yield _event("token", {"text": piece})
        if cached.citations:
            yield _event("citations", {"citations": cached.citations})
        report = GroundednessReport(
            score=cached.groundedness_score,
            unsupported=list(cached.meta.get("unsupported_claims") or []),
        )
        message = await self._save_answer(
            ctx,
            log,
            text=cached.content,
            citations=cached.citations,
            language=cached.language or language,
            report=report,
            meter=meter,
            timings=timings,
            total_ms=_ms(started),
            route=route,
            meta={
                "not_found": False,
                "suggestions": [],
                "unsupported_claims": report.unsupported,
                "standalone_question": cached.question,
                "invalid_citations": [],
                "route_details": dict(cached.meta.get("route_details") or {}),
                "cached": True,
                "cache_similarity": round(hit.similarity, 4),
                "cached_from": cached.source_message_id,
            },
            model=cached.model,
            provider=cached.provider,
        )
        yield _event("done", {"message": MessageRead.build(message).model_dump(mode="json")})

    # -- persistence --------------------------------------------------------------
    @staticmethod
    def _emit(log: QueryLog) -> None:
        """One structured log line per query (the row in ``query_logs`` has the same data)."""
        logger.info(
            "query completed",
            extra={
                "query_status": log.status.value,
                "route": log.route,
                "cache_hit": log.cache_hit,
                "fallback_used": log.fallback_used,
                "provider": log.provider,
                "model": log.model,
                "rewrite_ms": log.rewrite_ms,
                "retrieval_ms": log.retrieval_ms,
                "rerank_ms": log.rerank_ms,
                "generation_ms": log.generation_ms,
                "total_ms": log.total_ms,
                "tokens_in": log.tokens_in,
                "tokens_out": log.tokens_out,
                "cost_usd": float(log.cost_usd) if log.cost_usd is not None else None,
                "workspace_id": str(log.workspace_id),
            },
        )

    @staticmethod
    def _fill_log(log: QueryLog, meter: UsageMeter, timings: _Timings, total_ms: int) -> None:
        log.model, log.provider = meter.model, meter.provider
        log.fallback_used = meter.fallback_used
        log.rewrite_ms, log.retrieval_ms = timings.rewrite_ms, timings.retrieval_ms
        log.rerank_ms, log.generation_ms = timings.rerank_ms, timings.generation_ms
        log.total_ms = total_ms
        log.tokens_in, log.tokens_out = meter.tokens_in, meter.tokens_out
        log.cost_usd = meter.cost

    async def _save_answer(
        self,
        ctx: AskContext,
        log: QueryLog,
        *,
        text: str,
        citations: Sequence[dict[str, Any]],
        language: str,
        report: GroundednessReport,
        meter: UsageMeter,
        timings: _Timings,
        total_ms: int,
        route: Route,
        meta: dict[str, Any],
        model: str | None = None,
        provider: str | None = None,
    ) -> Message:
        """Save the answer and its query log. ``model``/``provider`` override the meter's
        (a cached answer keeps the model that originally wrote it)."""
        async with self._database.session() as session:
            message = Message(
                id=uuid.uuid4(),
                thread_id=ctx.thread_id,
                role=MessageRole.ASSISTANT,
                content=text,
                citations=list(citations),
                route=route.value,
                language=None if language == UNDETERMINED else language,
                groundedness_score=report.score,
                model=model or meter.model,
                provider=provider or meter.provider,
                latency_ms=total_ms,
                tokens_in=meter.tokens_in,
                tokens_out=meter.tokens_out,
                cost_usd=meter.cost,
                meta=meta,
            )
            session.add(message)
            self._fill_log(log, meter, timings, total_ms)
            log.message_id = message.id
            log.status = QueryStatus.NOT_FOUND if meta["not_found"] else QueryStatus.ANSWERED
            session.add(log)
            thread = await session.get(ChatThread, ctx.thread_id)
            if thread is not None:
                thread.last_message_at = utcnow()
            await session.commit()
        self._emit(log)
        return message

    async def _save_failure(
        self, log: QueryLog, meter: UsageMeter, timings: _Timings, total_ms: int, error: str
    ) -> None:
        try:
            async with self._database.session() as session:
                self._fill_log(log, meter, timings, total_ms)
                log.status = QueryStatus.ERROR
                log.error_message = error[:1000]
                log.cost_usd = meter.cost if meter.cost else Decimal(0)
                session.add(log)
                await session.commit()
            self._emit(log)
        except Exception:
            logger.exception("could not record the failed query")
