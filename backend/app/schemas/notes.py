"""Notes board schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.db.models import PinnedNote
from app.schemas.chat import CitationRead

NoteText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class NoteCreate(BaseModel):
    """Pin one of your answers."""

    thread_id: uuid.UUID
    message_id: uuid.UUID
    note: NoteText | None = None


class NoteUpdate(BaseModel):
    """Change the comment (empty clears it)."""

    note: NoteText | None = None


class NoteRead(BaseModel):
    """A pinned answer as shown on the board."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    message_id: uuid.UUID | None
    question: str
    answer: str
    citations: list[CitationRead]
    note: str | None
    created_by_id: uuid.UUID | None
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def build(cls, note: PinnedNote, author: str | None) -> NoteRead:
        """From the ORM row and the author's name."""
        return cls(
            id=note.id,
            workspace_id=note.workspace_id,
            message_id=note.message_id,
            question=note.question,
            answer=note.answer,
            citations=[CitationRead.model_validate(c) for c in note.citations or []],
            note=note.note,
            created_by_id=note.created_by_id,
            created_by_name=author,
            created_at=note.created_at,
            updated_at=note.updated_at,
        )


class NoteList(BaseModel):
    """A page of notes."""

    items: list[NoteRead]
    total: int
    limit: int
    offset: int
