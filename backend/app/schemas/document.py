"""Document and workspace API schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import AnyHttpUrl, BaseModel, Field, UrlConstraints

from app.db.models import Document, DocumentStatus, FileType, Workspace, WorkspaceRole

HttpUrl2048 = Annotated[
    AnyHttpUrl, UrlConstraints(max_length=2048, allowed_schemes=["http", "https"])
]


class WorkspaceRead(BaseModel):
    """A workspace and the caller's role in it."""

    id: uuid.UUID
    name: str
    description: str | None
    role: WorkspaceRole
    created_at: datetime

    @classmethod
    def build(cls, workspace: Workspace, role: WorkspaceRole) -> WorkspaceRead:
        """From the ORM row plus the membership role."""
        return cls(
            id=workspace.id,
            name=workspace.name,
            description=workspace.description,
            role=role,
            created_at=workspace.created_at,
        )


class DocumentRead(BaseModel):
    """A document as shown in the library."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    original_filename: str | None
    source_url: str | None
    file_type: FileType
    mime_type: str
    size_bytes: int
    status: DocumentStatus
    progress: int
    error_message: str | None
    language: str | None
    page_count: int | None
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime
    processed_at: datetime | None

    @classmethod
    def build(cls, document: Document) -> DocumentRead:
        """From the ORM row (warnings come from the ingestion metadata)."""
        return cls(
            id=document.id,
            workspace_id=document.workspace_id,
            title=document.title,
            original_filename=document.original_filename,
            source_url=document.source_url,
            file_type=document.file_type,
            mime_type=document.mime_type,
            size_bytes=document.size_bytes,
            status=document.status,
            progress=document.progress,
            error_message=document.error_message,
            language=document.language,
            page_count=document.page_count,
            warnings=list((document.meta or {}).get("warnings") or []),
            created_at=document.created_at,
            updated_at=document.updated_at,
            processed_at=document.processed_at,
        )


class DocumentUploadResult(BaseModel):
    """Per-file upload result. ``duplicate`` means identical content already existed."""

    document: DocumentRead
    duplicate: bool


class DocumentList(BaseModel):
    """A page of documents."""

    items: list[DocumentRead]
    total: int
    limit: int
    offset: int


class UrlImportRequest(BaseModel):
    """Import a public web page."""

    url: HttpUrl2048


class DocumentStatusEvent(BaseModel):
    """Payload of each ``status`` server-sent event."""

    workspace_id: uuid.UUID
    document_id: uuid.UUID
    status: DocumentStatus
    progress: int
    error: str | None = None
