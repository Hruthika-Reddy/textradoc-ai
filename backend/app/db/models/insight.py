"""Generated insights attached to a document (summary, quiz, glossary, ...)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, str_enum
from app.db.models.enums import InsightKind


class DocumentInsight(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One generated artefact per (document, kind, language); regenerating overwrites."""

    __tablename__ = "document_insights"
    __table_args__ = (UniqueConstraint("document_id", "kind", "language"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    kind: Mapped[InsightKind] = mapped_column(str_enum(InsightKind, "insight_kind"))
    language: Mapped[str] = mapped_column(String(8), default="en", server_default="en")
    content: Mapped[dict[str, Any]]
    model: Mapped[str | None] = mapped_column(String(100))
