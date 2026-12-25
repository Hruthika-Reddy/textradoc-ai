"""Queries for practice tests, attempts and flashcard reviews."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import (
    ChatThread,
    Document,
    FlashcardReview,
    Message,
    MessageRole,
    PracticeAttempt,
    PracticeTest,
)


class StudyRepository:
    """Everything is scoped to one user in one workspace."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # --- practice tests --------------------------------------------------------------
    async def get_test(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, test_id: uuid.UUID
    ) -> PracticeTest | None:
        result = await self._session.execute(
            select(PracticeTest).where(
                PracticeTest.id == test_id,
                PracticeTest.workspace_id == workspace_id,
                PracticeTest.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def list_tests(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, *, limit: int
    ) -> Sequence[PracticeTest]:
        result = await self._session.scalars(
            select(PracticeTest)
            .where(PracticeTest.workspace_id == workspace_id, PracticeTest.user_id == user_id)
            .order_by(PracticeTest.created_at.desc())
            .limit(limit)
        )
        return result.all()

    async def attempts_for_tests(self, test_ids: Sequence[uuid.UUID]) -> Sequence[PracticeAttempt]:
        if not test_ids:
            return []
        result = await self._session.scalars(
            select(PracticeAttempt)
            .where(PracticeAttempt.test_id.in_(test_ids))
            .order_by(PracticeAttempt.created_at)
        )
        return result.all()

    async def get_attempt(
        self, test_id: uuid.UUID, user_id: uuid.UUID, attempt_id: uuid.UUID
    ) -> PracticeAttempt | None:
        result = await self._session.execute(
            select(PracticeAttempt).where(
                PracticeAttempt.id == attempt_id,
                PracticeAttempt.test_id == test_id,
                PracticeAttempt.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def recent_attempts(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, *, limit: int
    ) -> Sequence[tuple[PracticeAttempt, PracticeTest]]:
        """Newest first, with their tests (for scores and topics)."""
        result = await self._session.execute(
            select(PracticeAttempt, PracticeTest)
            .join(PracticeTest, PracticeTest.id == PracticeAttempt.test_id)
            .where(
                PracticeAttempt.workspace_id == workspace_id,
                PracticeAttempt.user_id == user_id,
            )
            .order_by(PracticeAttempt.created_at.desc())
            .limit(limit)
        )
        return [(a, t) for a, t in result.all()]

    # --- flashcards ------------------------------------------------------------------
    async def upsert_review(
        self,
        *,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        document_id: uuid.UUID,
        card_key: str,
        front: str,
        known: bool,
    ) -> None:
        now = utcnow()
        stmt = insert(FlashcardReview).values(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            user_id=user_id,
            document_id=document_id,
            card_key=card_key,
            front=front,
            known=known,
            created_at=now,
            updated_at=now,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "document_id", "card_key"],
            set_={"known": known, "front": front, "updated_at": now},
        )
        await self._session.execute(stmt)

    async def reviews_for_document(
        self, user_id: uuid.UUID, document_id: uuid.UUID
    ) -> Sequence[FlashcardReview]:
        result = await self._session.scalars(
            select(FlashcardReview).where(
                FlashcardReview.user_id == user_id, FlashcardReview.document_id == document_id
            )
        )
        return result.all()

    async def flashcard_counts(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> Sequence[tuple[uuid.UUID, str, int, int]]:
        """(document id, title, known, learning) for live documents."""
        known = func.count().filter(FlashcardReview.known.is_(True))
        learning = func.count().filter(FlashcardReview.known.is_(False))
        result = await self._session.execute(
            select(Document.id, Document.title, known, learning)
            .join(Document, Document.id == FlashcardReview.document_id)
            .where(
                FlashcardReview.workspace_id == workspace_id,
                FlashcardReview.user_id == user_id,
                Document.deleted_at.is_(None),
            )
            .group_by(Document.id, Document.title)
            .order_by(Document.title)
        )
        return [(d, t, int(k), int(lr)) for d, t, k, lr in result.all()]

    async def activity_times(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, since: datetime
    ) -> list[datetime]:
        """When the user asked a question, finished a test or reviewed a card."""
        attempts = await self._session.scalars(
            select(PracticeAttempt.created_at).where(
                PracticeAttempt.workspace_id == workspace_id,
                PracticeAttempt.user_id == user_id,
                PracticeAttempt.created_at >= since,
            )
        )
        reviews = await self._session.scalars(
            select(FlashcardReview.updated_at).where(
                FlashcardReview.workspace_id == workspace_id,
                FlashcardReview.user_id == user_id,
                FlashcardReview.updated_at >= since,
            )
        )
        questions = await self._session.scalars(
            select(Message.created_at)
            .join(ChatThread, ChatThread.id == Message.thread_id)
            .where(
                ChatThread.workspace_id == workspace_id,
                ChatThread.user_id == user_id,
                Message.role == MessageRole.USER,
                Message.created_at >= since,
            )
        )
        return [*attempts.all(), *reviews.all(), *questions.all()]
