"""Answers pinned to a workspace's shared Notes board."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, Index, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PinnedNote(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A snapshot of a question and its cited answer, visible to every member.

    Chat threads are private, so the note copies the text and citations instead of
    pointing at a message other members cannot open.
    """

    __tablename__ = "pinned_notes"
    __table_args__ = (
        UniqueConstraint("workspace_id", "message_id"),
        Index("ix_pinned_notes_workspace_id_created_at", "workspace_id", "created_at"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    message_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL"), index=True
    )
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    citations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default="[]"
    )
    note: Mapped[str | None] = mapped_column(Text)
