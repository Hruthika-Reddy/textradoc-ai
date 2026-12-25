"""Pinned notes persistence."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PinnedNote, User
from app.repositories.chat import like_pattern


class NoteRepository:
    """Queries over a workspace's Notes board. Never commits."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, note: PinnedNote) -> None:
        """Stage a new note."""
        self._session.add(note)

    async def get(self, workspace_id: uuid.UUID, note_id: uuid.UUID) -> PinnedNote | None:
        """One note of the workspace."""
        note: PinnedNote | None = await self._session.scalar(
            select(PinnedNote).where(
                PinnedNote.workspace_id == workspace_id, PinnedNote.id == note_id
            )
        )
        return note

    async def get_by_message(
        self, workspace_id: uuid.UUID, message_id: uuid.UUID
    ) -> PinnedNote | None:
        """The note already made from this message, if any."""
        note: PinnedNote | None = await self._session.scalar(
            select(PinnedNote).where(
                PinnedNote.workspace_id == workspace_id, PinnedNote.message_id == message_id
            )
        )
        return note

    async def list_page(
        self, workspace_id: uuid.UUID, *, search: str | None, limit: int, offset: int
    ) -> tuple[list[tuple[PinnedNote, str | None]], int]:
        """Newest first, with the author's name. ``search`` matches question, answer, note."""
        conditions = [PinnedNote.workspace_id == workspace_id]
        if search:
            pattern = like_pattern(search)
            conditions.append(
                or_(
                    PinnedNote.question.ilike(pattern, escape="\\"),
                    PinnedNote.answer.ilike(pattern, escape="\\"),
                    PinnedNote.note.ilike(pattern, escape="\\"),
                )
            )
        total = await self._session.scalar(
            select(func.count()).select_from(PinnedNote).where(*conditions)
        )
        rows = await self._session.execute(
            select(PinnedNote, User.full_name)
            .outerjoin(User, User.id == PinnedNote.created_by_id)
            .where(*conditions)
            .order_by(PinnedNote.created_at.desc(), PinnedNote.id)
            .limit(limit)
            .offset(offset)
        )
        return [(note, name) for note, name in rows.all()], int(total or 0)

    async def author_name(self, note: PinnedNote) -> str | None:
        """Display name of the note's author."""
        if note.created_by_id is None:
            return None
        name: str | None = await self._session.scalar(
            select(User.full_name).where(User.id == note.created_by_id)
        )
        return name

    async def delete(self, note: PinnedNote) -> None:
        """Remove a note."""
        await self._session.delete(note)
