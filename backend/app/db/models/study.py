"""A user's practice tests, their attempts and flashcard progress (private to them)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class PracticeTest(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Multiple-choice questions written from one or more documents.

    ``questions`` holds the answers too; the API only reveals them with an attempt's
    results.
    """

    __tablename__ = "practice_tests"
    __table_args__ = (
        Index(
            "ix_practice_tests_workspace_id_user_id_created_at",
            "workspace_id",
            "user_id",
            "created_at",
        ),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(Text)
    document_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    difficulty: Mapped[str] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(8))
    time_limit_minutes: Mapped[int | None] = mapped_column(Integer)
    questions: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    model: Mapped[str | None] = mapped_column(String(100))


class PracticeAttempt(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """One sitting of a test: the chosen options and the score."""

    __tablename__ = "practice_attempts"
    __table_args__ = (
        Index(
            "ix_practice_attempts_workspace_id_user_id_created_at",
            "workspace_id",
            "user_id",
            "created_at",
        ),
    )

    test_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("practice_tests.id", ondelete="CASCADE"), index=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    answers: Mapped[list[int | None]] = mapped_column(JSONB, default=list, server_default="[]")
    correct: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)


class FlashcardReview(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Whether a user knows a flashcard ("known") or is still learning it."""

    __tablename__ = "flashcard_reviews"
    __table_args__ = (
        UniqueConstraint("user_id", "document_id", "card_key"),
        Index("ix_flashcard_reviews_workspace_id_user_id", "workspace_id", "user_id"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    card_key: Mapped[str] = mapped_column(String(64))
    front: Mapped[str] = mapped_column(Text)
    known: Mapped[bool] = mapped_column(Boolean)
