"""Chat threads, streamed answers and retrieval search."""

from __future__ import annotations

import uuid
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sse_starlette.sse import EventSourceResponse

from app.api.deps import ChatServiceDep, CurrentUser, rate_limit
from app.schemas.chat import (
    AskRequest,
    FeedbackRead,
    FeedbackRequest,
    MessageList,
    MessageRead,
    SearchHit,
    SearchRequest,
    SearchResponse,
    ThreadCreate,
    ThreadList,
    ThreadRead,
    ThreadUpdate,
)
from app.schemas.common import error_responses

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["chat"])


def content_disposition(filename: str) -> str:
    """Attachment header that survives non-ASCII titles (RFC 6266 / 5987)."""
    ascii_name = filename.encode("ascii", "ignore").decode() or "chat.md"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"


SSE_PING_SECONDS = 15


@router.post(
    "/threads",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 404),
    summary="Start a chat thread",
)
async def create_thread(
    workspace_id: uuid.UUID, body: ThreadCreate, user: CurrentUser, service: ChatServiceDep
) -> ThreadRead:
    return ThreadRead.build(await service.create_thread(workspace_id, user, body.title))


@router.get("/threads", responses=error_responses(401, 404), summary="My chat threads")
async def list_threads(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    service: ChatServiceDep,
    q: Annotated[str | None, Query(max_length=200, description="Title or message text")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ThreadList:
    items, total = await service.list_threads(
        workspace_id, user, search=q, limit=limit, offset=offset
    )
    return ThreadList(
        items=[ThreadRead.build(t) for t in items], total=total, limit=limit, offset=offset
    )


@router.get("/threads/{thread_id}", responses=error_responses(401, 404), summary="Get a thread")
async def get_thread(
    workspace_id: uuid.UUID, thread_id: uuid.UUID, user: CurrentUser, service: ChatServiceDep
) -> ThreadRead:
    return ThreadRead.build(await service.get_thread(workspace_id, thread_id, user))


@router.patch(
    "/threads/{thread_id}", responses=error_responses(401, 404, 422), summary="Rename a thread"
)
async def rename_thread(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    body: ThreadUpdate,
    user: CurrentUser,
    service: ChatServiceDep,
) -> ThreadRead:
    return ThreadRead.build(await service.rename_thread(workspace_id, thread_id, user, body.title))


@router.delete(
    "/threads/{thread_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 404),
    summary="Delete a thread",
)
async def delete_thread(
    workspace_id: uuid.UUID, thread_id: uuid.UUID, user: CurrentUser, service: ChatServiceDep
) -> None:
    await service.delete_thread(workspace_id, thread_id, user)


@router.get(
    "/threads/{thread_id}/messages",
    responses=error_responses(401, 404),
    summary="Thread history (oldest first)",
)
async def list_messages(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    user: CurrentUser,
    service: ChatServiceDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> MessageList:
    items, total, ratings = await service.list_messages(
        workspace_id, thread_id, user, limit=limit, offset=offset
    )
    return MessageList(
        items=[MessageRead.build(m, ratings.get(m.id)) for m in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.put(
    "/threads/{thread_id}/messages/{message_id}/feedback",
    responses=error_responses(400, 401, 404, 422),
    summary="Rate an answer (thumbs up/down + optional comment)",
)
async def set_feedback(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    body: FeedbackRequest,
    user: CurrentUser,
    service: ChatServiceDep,
) -> FeedbackRead:
    feedback = await service.set_feedback(
        workspace_id, thread_id, message_id, user, rating=body.rating, comment=body.comment
    )
    return FeedbackRead.build(feedback)


@router.delete(
    "/threads/{thread_id}/messages/{message_id}/feedback",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 404),
    summary="Withdraw your rating",
)
async def clear_feedback(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    message_id: uuid.UUID,
    user: CurrentUser,
    service: ChatServiceDep,
) -> None:
    await service.clear_feedback(workspace_id, thread_id, message_id, user)


@router.get(
    "/threads/{thread_id}/export",
    response_class=Response,
    responses={200: {"content": {"text/markdown": {}}}, **error_responses(401, 404)},
    summary="Download the conversation as Markdown",
)
async def export_thread(
    workspace_id: uuid.UUID, thread_id: uuid.UUID, user: CurrentUser, service: ChatServiceDep
) -> Response:
    body, filename = await service.export_markdown(workspace_id, thread_id, user)
    return Response(
        content=body.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": content_disposition(filename)},
    )


@router.post(
    "/threads/{thread_id}/ask",
    dependencies=[Depends(rate_limit("ask"))],
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {}}}, **error_responses(401, 404, 503)},
    summary="Ask a question (answer streams as Server-Sent Events)",
)
async def ask(
    workspace_id: uuid.UUID,
    thread_id: uuid.UUID,
    body: AskRequest,
    user: CurrentUser,
    service: ChatServiceDep,
) -> EventSourceResponse:
    """Events: ``status``, ``start``, ``token``, ``citations``, then ``done`` (the saved
    assistant message) or ``error``. Use ``fetch`` with a streamed body to consume it
    (``EventSource`` cannot send POST requests).
    """
    context = await service.prepare_ask(workspace_id, thread_id, user, body)
    return EventSourceResponse(
        service.answer(context),
        ping=SSE_PING_SECONDS,
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )


@router.post(
    "/search",
    responses=error_responses(401, 404),
    summary="Hybrid retrieval only (no LLM)",
)
async def search(
    workspace_id: uuid.UUID, body: SearchRequest, user: CurrentUser, service: ChatServiceDep
) -> SearchResponse:
    result = await service.search(workspace_id, user, body.query, body.filters)
    return SearchResponse(
        found=result.found,
        top_score=result.top_score,
        retrieval_ms=result.retrieval_ms,
        rerank_ms=result.rerank_ms,
        hits=[
            SearchHit(
                chunk_id=c.row.id,
                document_id=c.row.document_id,
                document_title=c.row.document_title,
                page=c.row.page_start,
                heading_path=c.row.heading_path,
                chunk_type=str(c.row.chunk_type),
                content=c.row.content,
                score=round(c.score, 4),
            )
            for c in result.candidates[:20]
        ],
    )
