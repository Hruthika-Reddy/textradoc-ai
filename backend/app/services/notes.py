"""The workspace Notes board: answers pinned for everyone in the workspace.

* Editors and owners pin answers from their own chats; every member can read them.
* A note is a snapshot (question, answer, citations), because threads are private.
* The author or a workspace owner may edit the comment or unpin.
"""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import BadRequestError, ConflictError, NotFoundError, PermissionDeniedError
from app.db.models import MessageRole, PinnedNote, User, WorkspaceRole
from app.repositories.chat import ChatRepository
from app.repositories.notes import NoteRepository
from app.services.access import WorkspaceAccess


class NoteService:
    """Pin, list, annotate and unpin answers."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._notes = NoteRepository(session)
        self._chat = ChatRepository(session)
        self._access = WorkspaceAccess(session)

    async def pin(
        self,
        workspace_id: uuid.UUID,
        user: User,
        *,
        thread_id: uuid.UUID,
        message_id: uuid.UUID,
        note: str | None,
    ) -> tuple[PinnedNote, str | None]:
        """Pin one of the user's answers.

        Raises:
            NotFoundError: the thread or message is not the user's.
            BadRequestError: the message is not an answer, or it is a "not found" reply.
            ConflictError: the answer is already pinned.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.EDITOR)
        thread = await self._chat.get_thread(workspace_id, thread_id, user.id)
        message = await self._chat.get_message(thread_id, message_id) if thread else None
        if message is None:
            raise NotFoundError("Message not found.")
        if message.role is not MessageRole.ASSISTANT:
            raise BadRequestError("Only answers can be pinned.")
        if (message.meta or {}).get("not_found"):
            raise BadRequestError("This answer has nothing to pin.")
        if await self._notes.get_by_message(workspace_id, message.id) is not None:
            raise ConflictError("This answer is already pinned.")
        question = await self._question_for(thread_id, message.id)
        pinned = PinnedNote(
            workspace_id=workspace_id,
            message_id=message.id,
            created_by_id=user.id,
            question=question,
            answer=message.content,
            citations=list(message.citations or []),
            note=note or None,
        )
        self._notes.add(pinned)
        await self._session.commit()
        return pinned, user.full_name

    async def list_notes(
        self, workspace_id: uuid.UUID, user: User, *, search: str | None, limit: int, offset: int
    ) -> tuple[list[tuple[PinnedNote, str | None]], int]:
        """The board, newest first (any member)."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        query = search.strip() if search and search.strip() else None
        return await self._notes.list_page(workspace_id, search=query, limit=limit, offset=offset)

    async def update_note(
        self, workspace_id: uuid.UUID, note_id: uuid.UUID, user: User, note: str | None
    ) -> tuple[PinnedNote, str | None]:
        """Change the comment on a pinned answer."""
        pinned = await self._editable(workspace_id, note_id, user)
        pinned.note = note or None
        await self._session.commit()
        return pinned, await self._notes.author_name(pinned)

    async def unpin(self, workspace_id: uuid.UUID, note_id: uuid.UUID, user: User) -> None:
        """Remove from the board."""
        pinned = await self._editable(workspace_id, note_id, user)
        await self._notes.delete(pinned)
        await self._session.commit()

    async def _editable(
        self, workspace_id: uuid.UUID, note_id: uuid.UUID, user: User
    ) -> PinnedNote:
        role = await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        pinned = await self._notes.get(workspace_id, note_id)
        if pinned is None:
            raise NotFoundError("Note not found.")
        if pinned.created_by_id != user.id and role is not WorkspaceRole.OWNER:
            raise PermissionDeniedError(
                "Only the author or a workspace owner can change this note."
            )
        return pinned

    async def _question_for(self, thread_id: uuid.UUID, answer_id: uuid.UUID) -> str:
        """The user question right before the answer."""
        history = await self._chat.all_messages(thread_id)
        question = ""
        for message in history:
            if message.id == answer_id:
                break
            if message.role is MessageRole.USER:
                question = message.content
        return question
