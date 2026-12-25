"""Document library endpoints, scoped to a workspace."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile, status
from sse_starlette.sse import EventSourceResponse

from app.api.deps import CurrentUser, DocumentServiceDep, ProgressBrokerDep, SettingsDep, rate_limit
from app.core.errors import PayloadTooLargeError
from app.db.models import DocumentStatus, FileType
from app.schemas.common import error_responses
from app.schemas.document import (
    DocumentList,
    DocumentRead,
    DocumentStatusEvent,
    DocumentUploadResult,
    UrlImportRequest,
)
from app.services.documents import IncomingFile
from app.services.file_validation import safe_filename
from app.services.progress import ProgressEvent

router = APIRouter(prefix="/workspaces/{workspace_id}/documents", tags=["documents"])

# Formats a browser may render inline. Anything else (e.g. fetched HTML) is served as
# a download, so stored third-party markup can never run in our origin.
_INLINE_TYPES = frozenset({FileType.PDF, FileType.TXT, FileType.MARKDOWN})
SSE_PING_SECONDS = 15


def _status_event(event: ProgressEvent) -> dict[str, str]:
    payload = DocumentStatusEvent(
        workspace_id=event.workspace_id,
        document_id=event.document_id,
        status=event.status,
        progress=event.progress,
        error=event.error,
    )
    return {"event": "status", "data": payload.model_dump_json()}


@router.post(
    "",
    dependencies=[Depends(rate_limit("upload"))],
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(400, 403, 404, 413, 415),
    summary="Upload files (processed in the background)",
)
async def upload_documents(
    workspace_id: uuid.UUID,
    request: Request,
    files: Annotated[list[UploadFile], File(description="PDF, DOCX, PPTX, TXT or Markdown")],
    user: CurrentUser,
    service: DocumentServiceDep,
    settings: SettingsDep,
) -> list[DocumentUploadResult]:
    max_bytes = settings.max_upload_bytes
    declared = int(request.headers.get("content-length") or 0)
    if declared > max_bytes * settings.max_files_per_upload + 1024 * 1024:
        raise PayloadTooLargeError(f"Uploads are limited to {settings.max_upload_mb} MB per file.")

    incoming: list[IncomingFile] = []
    for upload in files:
        data = await upload.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise PayloadTooLargeError(
                f"'{safe_filename(upload.filename or 'file')}' is larger than "
                f"{settings.max_upload_mb} MB."
            )
        incoming.append(IncomingFile(filename=upload.filename or "untitled", data=data))

    outcomes = await service.upload_files(workspace_id, user, incoming)
    return [
        DocumentUploadResult(document=DocumentRead.build(o.document), duplicate=o.duplicate)
        for o in outcomes
    ]


@router.post(
    "/url",
    dependencies=[Depends(rate_limit("upload"))],
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(400, 403, 404, 415, 422),
    summary="Import a public web page",
)
async def import_url(
    workspace_id: uuid.UUID,
    body: UrlImportRequest,
    user: CurrentUser,
    service: DocumentServiceDep,
) -> DocumentUploadResult:
    outcome = await service.import_url(workspace_id, user, str(body.url))
    return DocumentUploadResult(
        document=DocumentRead.build(outcome.document), duplicate=outcome.duplicate
    )


@router.get("", responses=error_responses(401, 404), summary="List documents")
async def list_documents(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
    status_filter: Annotated[DocumentStatus | None, Query(alias="status")] = None,
    file_type: FileType | None = None,
    q: Annotated[str | None, Query(max_length=200, description="Title contains")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> DocumentList:
    page = await service.list_documents(
        workspace_id,
        user,
        status=status_filter,
        file_type=file_type,
        search=q,
        limit=limit,
        offset=offset,
    )
    return DocumentList(
        items=[DocumentRead.build(d) for d in page.items],
        total=page.total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/events",
    response_class=EventSourceResponse,
    responses={200: {"content": {"text/event-stream": {}}}, **error_responses(401, 404)},
    summary="Live ingestion status (Server-Sent Events)",
)
async def document_events(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
    broker: ProgressBrokerDep,
) -> EventSourceResponse:
    """Streams ``status`` events. Starts with the current state of every document still
    in progress, then pushes each change as the worker reports it.
    """
    subscription = broker.subscribe(workspace_id)
    await subscription.start()  # subscribe *before* the snapshot so no update is missed
    try:
        snapshot = await service.in_progress(workspace_id, user)
    except BaseException:
        await subscription.close()
        raise

    async def stream() -> AsyncIterator[dict[str, Any]]:
        try:
            for document in snapshot:
                yield _status_event(
                    ProgressEvent(
                        document.workspace_id,
                        document.id,
                        document.status,
                        document.progress,
                        document.error_message,
                    )
                )
            async for event in subscription.events():
                yield _status_event(event)
        finally:
            await subscription.close()

    return EventSourceResponse(stream(), ping=SSE_PING_SECONDS)


@router.get("/{document_id}", responses=error_responses(401, 404), summary="Get a document")
async def get_document(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
) -> DocumentRead:
    return DocumentRead.build(await service.get_document(workspace_id, document_id, user))


@router.get(
    "/{document_id}/file",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}}}, **error_responses(401, 404)},
    summary="Original file (for the viewer)",
)
async def get_document_file(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
) -> Response:
    document, data = await service.read_original(workspace_id, document_id, user)
    name = document.original_filename or f"{document.title}"
    disposition = "inline" if document.file_type in _INLINE_TYPES else "attachment"
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "private, max-age=3600",
        },
    )


@router.post(
    "/{document_id}/reprocess",
    dependencies=[Depends(rate_limit("upload"))],
    status_code=status.HTTP_202_ACCEPTED,
    responses=error_responses(401, 403, 404, 409),
    summary="Run ingestion again",
)
async def reprocess_document(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
) -> DocumentRead:
    return DocumentRead.build(await service.reprocess(workspace_id, document_id, user))


@router.delete(
    "/{document_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404),
    summary="Delete a document",
)
async def delete_document(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user: CurrentUser,
    service: DocumentServiceDep,
) -> None:
    await service.delete(workspace_id, document_id, user)
