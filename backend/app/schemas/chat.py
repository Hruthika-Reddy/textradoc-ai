"""Chat, ask and search schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.db.models import ChatThread, Feedback, FileType, Message, MessageRole

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SearchFilters(BaseModel):
    """Optional metadata filters (always combined with workspace access control)."""

    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    file_types: list[FileType] = Field(default_factory=list)
    uploaded_from: datetime | None = None
    uploaded_to: datetime | None = None


class ThreadCreate(BaseModel):
    """Start a thread (the title defaults to the first question)."""

    title: Title | None = None


class ThreadUpdate(BaseModel):
    """Rename a thread."""

    title: Title


class ThreadRead(BaseModel):
    """A chat thread."""

    id: uuid.UUID
    workspace_id: uuid.UUID
    title: str
    created_at: datetime
    updated_at: datetime
    last_message_at: datetime | None

    @classmethod
    def build(cls, thread: ChatThread) -> ThreadRead:
        """From the ORM row."""
        return cls(
            id=thread.id,
            workspace_id=thread.workspace_id,
            title=thread.title,
            created_at=thread.created_at,
            updated_at=thread.updated_at,
            last_message_at=thread.last_message_at,
        )


class ThreadList(BaseModel):
    """A page of threads."""

    items: list[ThreadRead]
    total: int
    limit: int
    offset: int


class CitationRead(BaseModel):
    """Where ``[index]`` points: the document, page and passages to highlight."""

    index: int
    chunk_id: uuid.UUID
    chunk_ids: list[uuid.UUID]
    document_id: uuid.UUID
    document_title: str
    file_type: FileType
    page: int | None
    page_end: int | None
    heading_path: list[str]
    chunk_type: str
    bboxes: list[dict[str, Any]]
    snippet: str
    score: float


class FeedbackRequest(BaseModel):
    """Thumbs up (1) or down (-1), with an optional comment."""

    rating: Literal[1, -1]
    comment: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class FeedbackRead(BaseModel):
    """The caller's rating of a message."""

    rating: int
    comment: str | None
    updated_at: datetime

    @classmethod
    def build(cls, feedback: Feedback) -> FeedbackRead:
        """From the ORM row."""
        return cls(rating=feedback.rating, comment=feedback.comment, updated_at=feedback.updated_at)


class MessageRead(BaseModel):
    """A chat message. Assistant messages carry citations and quality signals."""

    id: uuid.UUID
    thread_id: uuid.UUID
    role: MessageRole
    content: str
    citations: list[CitationRead]
    language: str | None
    groundedness_score: float | None
    unsupported_claims: list[str]
    not_found: bool
    suggestions: list[str]
    model: str | None
    provider: str | None
    route: str | None = None
    route_details: dict[str, Any] = Field(default_factory=dict)
    cached: bool = False
    feedback: FeedbackRead | None = None
    latency_ms: int | None
    tokens_in: int | None
    tokens_out: int | None
    created_at: datetime

    @classmethod
    def build(cls, message: Message, feedback: Feedback | None = None) -> MessageRead:
        """From the ORM row (extras live in ``meta``) and the caller's rating."""
        meta = message.meta or {}
        return cls(
            id=message.id,
            thread_id=message.thread_id,
            role=message.role,
            content=message.content,
            citations=[CitationRead.model_validate(c) for c in message.citations or []],
            language=message.language,
            groundedness_score=message.groundedness_score,
            unsupported_claims=list(meta.get("unsupported_claims") or []),
            not_found=bool(meta.get("not_found", False)),
            suggestions=list(meta.get("suggestions") or []),
            model=message.model,
            provider=message.provider,
            route=message.route,
            route_details=dict(meta.get("route_details") or {}),
            cached=bool(meta.get("cached", False)),
            feedback=FeedbackRead.build(feedback) if feedback is not None else None,
            latency_ms=message.latency_ms,
            tokens_in=message.tokens_in,
            tokens_out=message.tokens_out,
            created_at=message.created_at,
        )


class MessageList(BaseModel):
    """A page of messages, oldest first."""

    items: list[MessageRead]
    total: int
    limit: int
    offset: int


class AskRequest(BaseModel):
    """A question in a thread. The answer streams back as Server-Sent Events."""

    question: Question
    filters: SearchFilters = Field(default_factory=SearchFilters)
    multi_query: bool | None = Field(
        default=None, description="Expand into 3 query variants (default: server setting)."
    )


class SearchRequest(BaseModel):
    """Retrieval only (no LLM): useful for debugging and evaluation."""

    query: Question
    filters: SearchFilters = Field(default_factory=SearchFilters)

    @field_validator("query")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("query must not be blank")
        return value


class SearchHit(BaseModel):
    """A re-ranked child chunk."""

    chunk_id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    page: int | None
    heading_path: list[str]
    chunk_type: str
    content: str
    score: float


class SearchResponse(BaseModel):
    """Re-ranked hits and whether they pass the confidence gate."""

    found: bool
    top_score: float | None
    hits: list[SearchHit]
    retrieval_ms: int
    rerank_ms: int
