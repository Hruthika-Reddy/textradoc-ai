"""The workspace Notes board (pinned answers)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, status

from app.api.deps import CurrentUser, NoteServiceDep
from app.schemas.common import error_responses
from app.schemas.notes import NoteCreate, NoteList, NoteRead, NoteUpdate

router = APIRouter(prefix="/workspaces/{workspace_id}/notes", tags=["notes"])


@router.get("", responses=error_responses(401, 404), summary="Pinned answers")
async def list_notes(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    service: NoteServiceDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NoteList:
    items, total = await service.list_notes(
        workspace_id, user, search=q, limit=limit, offset=offset
    )
    return NoteList(
        items=[NoteRead.build(n, author) for n, author in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 403, 404, 409, 422),
    summary="Pin one of your answers (editors and owners)",
)
async def pin_answer(
    workspace_id: uuid.UUID, body: NoteCreate, user: CurrentUser, service: NoteServiceDep
) -> NoteRead:
    note, author = await service.pin(
        workspace_id, user, thread_id=body.thread_id, message_id=body.message_id, note=body.note
    )
    return NoteRead.build(note, author)


@router.patch(
    "/{note_id}",
    responses=error_responses(401, 403, 404, 422),
    summary="Edit the comment (author or owner)",
)
async def update_note(
    workspace_id: uuid.UUID,
    note_id: uuid.UUID,
    body: NoteUpdate,
    user: CurrentUser,
    service: NoteServiceDep,
) -> NoteRead:
    note, author = await service.update_note(workspace_id, note_id, user, body.note)
    return NoteRead.build(note, author)


@router.delete(
    "/{note_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404),
    summary="Unpin (author or owner)",
)
async def unpin(
    workspace_id: uuid.UUID, note_id: uuid.UUID, user: CurrentUser, service: NoteServiceDep
) -> None:
    await service.unpin(workspace_id, note_id, user)
