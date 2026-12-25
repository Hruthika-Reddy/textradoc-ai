"""Document insights: an automatic overview after ingestion, study aids on demand.

:class:`InsightGenerator` holds the LLM logic and is shared by the Celery worker
(automatic overview) and the API (on-demand kinds). :class:`InsightService` adds
workspace access checks for the API.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    ServiceUnavailableError,
)
from app.db.base import utcnow
from app.db.models import (
    Document,
    DocumentInsight,
    DocumentStatus,
    InsightKind,
    User,
    WorkspaceRole,
)
from app.db.session import Database
from app.repositories.documents import DocumentRepository
from app.repositories.insights import InsightRepository
from app.schemas.insights import OVERVIEW_KINDS, STUDY_MODELS, Overview
from app.services.access import WorkspaceAccess
from app.services.generation.insight_prompts import overview_messages, study_messages
from app.services.language import UNDETERMINED
from app.services.llm_providers.base import (
    ChatMessage,
    GenerationOptions,
    LLMError,
    LLMProvider,
    parse_json_object,
)
from app.services.tokenization import ApproximateTokenizer

logger = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

_OPTIONS = GenerationOptions(temperature=0.2, max_output_tokens=4000, json_mode=True)
# How long after ingestion the UI should keep waiting for the automatic overview.
OVERVIEW_GRACE = timedelta(minutes=3)


class InsightGenerationError(Exception):
    """The model's output could not be turned into a valid insight."""


def select_text(sections: Sequence[str], max_tokens: int) -> str:
    """The document text, or an even sample of its sections when it is too long."""
    tokenizer = ApproximateTokenizer()
    costs = [tokenizer.count(s) for s in sections]
    if sum(costs) <= max_tokens:
        return "\n\n".join(sections)
    # Walk the sections with a stride so the sample spans the whole document.
    stride = max(1, round(sum(costs) / max_tokens))
    picked: list[str] = []
    used = 0
    for index in range(0, len(sections), stride):
        if used + costs[index] > max_tokens:
            if not picked:  # one enormous section: keep its beginning
                ratio = max_tokens / max(costs[index], 1)
                picked.append(sections[index][: int(len(sections[index]) * ratio)])
            break
        picked.append(sections[index])
        used += costs[index]
    return "\n\n[...]\n\n".join(picked)


class InsightGenerator:
    """LLM calls that produce and store insights."""

    def __init__(self, database: Database, llm: LLMProvider, *, max_input_tokens: int) -> None:
        self._db = database
        self._llm = llm
        self._max_tokens = max_input_tokens

    async def _document_text(self, document_id: uuid.UUID) -> tuple[Document, str]:
        async with self._db.session() as session:
            document = await DocumentRepository(session).get_by_id(document_id)
            if document is None or document.deleted_at is not None:
                raise NotFoundError("Document not found.")
            sections = await InsightRepository(session).section_texts(document_id)
        if not sections:
            raise BadRequestError("This document has no text to analyse yet.")
        return document, select_text(sections, self._max_tokens)

    async def _call(self, messages: list[ChatMessage], model: type[ModelT]) -> tuple[ModelT, str]:
        """One JSON call, validated; retried once with the validation error."""
        last_error = ""
        for _attempt in range(2):
            attempt_messages = messages
            if last_error:
                attempt_messages = [
                    *messages,
                    ChatMessage(
                        "user",
                        f"Your previous JSON was invalid ({last_error}). Return valid JSON only.",
                    ),
                ]
            completion = await self._llm.complete(attempt_messages, _OPTIONS)
            try:
                return model.model_validate(
                    parse_json_object(completion.text)
                ), completion.usage.model
            except (ValueError, ValidationError) as exc:
                last_error = str(exc)[:300]
        raise InsightGenerationError(last_error)

    async def generate_overview(self, document_id: uuid.UUID) -> None:
        """Summary, topics, entities and suggested questions (one LLM call)."""
        document, text = await self._document_text(document_id)
        language = document.language or UNDETERMINED
        result, model = await self._call(overview_messages(document.title, text), Overview)
        contents: dict[InsightKind, dict[str, Any]] = {
            InsightKind.SUMMARY: {"summary": result.summary},
            InsightKind.TOPICS: {"topics": [t.model_dump() for t in result.topics]},
            InsightKind.ENTITIES: {"entities": [e.model_dump() for e in result.entities]},
            InsightKind.SUGGESTED_QUESTIONS: {"questions": result.suggested_questions},
        }
        async with self._db.session() as session:
            repo = InsightRepository(session)
            for kind, content in contents.items():
                await repo.upsert(document.id, kind, language, content, model)
            await session.commit()
        logger.info("document overview generated", extra={"document_id": str(document_id)})

    async def generate_study(self, document_id: uuid.UUID, kind: InsightKind) -> None:
        """Flashcards, quiz, glossary or mind map."""
        document, text = await self._document_text(document_id)
        model_cls = STUDY_MODELS[kind]
        result, model = await self._call(study_messages(kind, document.title, text), model_cls)
        async with self._db.session() as session:
            await InsightRepository(session).upsert(
                document.id,
                kind,
                document.language or UNDETERMINED,
                result.model_dump(),
                model,
            )
            await session.commit()


class InsightService:
    """Insights behind workspace access control."""

    def __init__(
        self, session: AsyncSession, settings: Settings, database: Database, llm: LLMProvider
    ) -> None:
        self._session = session
        self._settings = settings
        self._database = database
        self._llm = llm
        self._documents = DocumentRepository(session)
        self._insights = InsightRepository(session)
        self._access = WorkspaceAccess(session)

    async def _document(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> Document:
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        document = await self._documents.get(workspace_id, document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        return document

    async def list_insights(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> tuple[list[DocumentInsight], bool]:
        """Stored insights, and whether the automatic overview is still on its way."""
        document = await self._document(workspace_id, document_id, user)
        items = await self._insights.list_for_document(document.id)
        has_overview = any(i.kind in OVERVIEW_KINDS for i in items)
        recently_ready = (
            document.status is DocumentStatus.READY
            and document.processed_at is not None
            and utcnow() - document.processed_at < OVERVIEW_GRACE
        )
        expected = (
            self._settings.insights_auto_generate
            and bool(getattr(self._llm, "providers", True))
            and (document.status is not DocumentStatus.READY or recently_ready)
        )
        return items, expected and not has_overview and document.status is not DocumentStatus.FAILED

    async def generate(
        self,
        workspace_id: uuid.UUID,
        document_id: uuid.UUID,
        user: User,
        kind: InsightKind,
    ) -> list[DocumentInsight]:
        """Generate one kind now ("summary" regenerates the whole overview)."""
        document = await self._document(workspace_id, document_id, user)
        if document.status is not DocumentStatus.READY:
            raise ConflictError("The document is still being processed.")
        if not getattr(self._llm, "providers", True):
            raise ServiceUnavailableError("No language model is configured.")
        generator = InsightGenerator(
            self._database, self._llm, max_input_tokens=self._settings.insights_max_input_tokens
        )
        try:
            if kind in OVERVIEW_KINDS:
                await generator.generate_overview(document.id)
            else:
                await generator.generate_study(document.id, kind)
        except InsightGenerationError as exc:
            raise ServiceUnavailableError(
                "The model returned an unusable result. Please try again."
            ) from exc
        except LLMError as exc:
            raise ServiceUnavailableError(
                "The language model is unavailable right now. Please try again."
            ) from exc
        document_id = document.id  # read before expiring: no lazy reloads in async code
        # The generator wrote through its own session; drop this session's stale copies.
        self._session.expire_all()
        return await self._insights.list_for_document(document_id)
