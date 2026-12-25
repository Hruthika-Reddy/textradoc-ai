"""Chat threads, messages and query logs."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import ChatThread, Feedback, Message, MessageRole, QueryLog


def like_pattern(text: str) -> str:
    """``%text%`` with LIKE wildcards escaped (use with ``escape='\\\\'``)."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class ChatRepository:
    """Queries for the chat feature. Never commits."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, obj: ChatThread | Message | QueryLog) -> None:
        """Stage a new row."""
        self._session.add(obj)

    async def get_thread(
        self, workspace_id: uuid.UUID, thread_id: uuid.UUID, user_id: uuid.UUID
    ) -> ChatThread | None:
        """A live thread owned by ``user_id`` in the workspace."""
        thread: ChatThread | None = await self._session.scalar(
            select(ChatThread).where(
                ChatThread.id == thread_id,
                ChatThread.workspace_id == workspace_id,
                ChatThread.user_id == user_id,
                ChatThread.deleted_at.is_(None),
            )
        )
        return thread

    async def list_threads(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        *,
        search: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[ChatThread], int]:
        """Most recently active first. ``search`` matches titles and message text."""
        conditions = [
            ChatThread.workspace_id == workspace_id,
            ChatThread.user_id == user_id,
            ChatThread.deleted_at.is_(None),
        ]
        if search:
            pattern = like_pattern(search)
            conditions.append(
                ChatThread.title.ilike(pattern, escape="\\")
                | exists().where(
                    Message.thread_id == ChatThread.id,
                    Message.content.ilike(pattern, escape="\\"),
                )
            )
        total = await self._session.scalar(
            select(func.count()).select_from(ChatThread).where(*conditions)
        )
        rows = await self._session.scalars(
            select(ChatThread)
            .where(*conditions)
            .order_by(
                func.coalesce(ChatThread.last_message_at, ChatThread.created_at).desc(),
                ChatThread.id,
            )
            .limit(limit)
            .offset(offset)
        )
        return list(rows), int(total or 0)

    async def list_messages(
        self, thread_id: uuid.UUID, *, limit: int, offset: int
    ) -> tuple[list[Message], int]:
        """Oldest first."""
        total = await self._session.scalar(
            select(func.count()).select_from(Message).where(Message.thread_id == thread_id)
        )
        rows = await self._session.scalars(
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(Message.created_at, Message.id)
            .limit(limit)
            .offset(offset)
        )
        return list(rows), int(total or 0)

    async def get_message(self, thread_id: uuid.UUID, message_id: uuid.UUID) -> Message | None:
        """One message of the thread."""
        message: Message | None = await self._session.scalar(
            select(Message).where(Message.id == message_id, Message.thread_id == thread_id)
        )
        return message

    async def all_messages(self, thread_id: uuid.UUID) -> list[Message]:
        """Every user/assistant message, oldest first (for export)."""
        rows = await self._session.scalars(
            select(Message)
            .where(
                Message.thread_id == thread_id,
                Message.role.in_([MessageRole.USER, MessageRole.ASSISTANT]),
            )
            .order_by(Message.created_at, Message.id)
        )
        return list(rows)

    # -- feedback -----------------------------------------------------------------
    async def upsert_feedback(
        self, message_id: uuid.UUID, user_id: uuid.UUID, rating: int, comment: str | None
    ) -> Feedback:
        """One rating per user and message; a new one replaces the old."""
        stmt = (
            insert(Feedback)
            .values(message_id=message_id, user_id=user_id, rating=rating, comment=comment)
            .on_conflict_do_update(
                index_elements=[Feedback.message_id, Feedback.user_id],
                set_={"rating": rating, "comment": comment, "updated_at": utcnow()},
            )
            .returning(Feedback)
            .execution_options(populate_existing=True)
        )
        feedback: Feedback = (await self._session.scalars(stmt)).one()
        return feedback

    async def delete_feedback(self, message_id: uuid.UUID, user_id: uuid.UUID) -> bool:
        """Remove the user's rating; True if there was one."""
        feedback = await self._session.scalar(
            select(Feedback).where(Feedback.message_id == message_id, Feedback.user_id == user_id)
        )
        if feedback is None:
            return False
        await self._session.delete(feedback)
        return True

    async def feedback_for(
        self, message_ids: Sequence[uuid.UUID], user_id: uuid.UUID
    ) -> dict[uuid.UUID, Feedback]:
        """The user's ratings for these messages, by message id."""
        if not message_ids:
            return {}
        rows = await self._session.scalars(
            select(Feedback).where(
                Feedback.message_id.in_(message_ids), Feedback.user_id == user_id
            )
        )
        return {f.message_id: f for f in rows}

    async def recent_messages(
        self, thread_id: uuid.UUID, *, limit: int, exclude: Sequence[uuid.UUID] = ()
    ) -> list[Message]:
        """The last ``limit`` messages, oldest first."""
        stmt = select(Message).where(Message.thread_id == thread_id)
        if exclude:
            stmt = stmt.where(Message.id.not_in(exclude))
        rows = await self._session.scalars(
            stmt.order_by(Message.created_at.desc(), Message.id.desc()).limit(limit)
        )
        return list(reversed(list(rows)))
