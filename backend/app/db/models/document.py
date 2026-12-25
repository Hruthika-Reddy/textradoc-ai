"""Documents, their pages, and the searchable chunks derived from them."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CHAR,
    BigInteger,
    CheckConstraint,
    Computed,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    CreatedAtMixin,
    SoftDeleteMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
    str_enum,
)
from app.db.models.enums import ChunkLevel, ChunkType, DocumentStatus, FileType

# BAAI/bge-m3 dense vectors. Switching to a model with another dimension needs a
# migration (and a re-embed), so it is a schema constant, not a runtime setting.
EMBEDDING_DIM = 1024

# 'simple' = no stemming or stop words. Language-specific configs would mangle
# Telugu/Hindi/Kannada; bge-m3 handles semantics, keyword search handles exact terms.
TSVECTOR_CONFIG = "simple"


class Document(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    """An uploaded file or fetched URL, and its ingestion state."""

    __tablename__ = "documents"
    __table_args__ = (
        # Dedupe per workspace by content, ignoring soft-deleted rows.
        Index(
            "uq_documents_workspace_id_content_hash",
            "workspace_id",
            "content_hash",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_documents_workspace_id_status", "workspace_id", "status"),
        Index("ix_documents_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_documents_status_updated_at", "status", "updated_at"),
        CheckConstraint("progress BETWEEN 0 AND 100", name="progress_range"),
    )

    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    title: Mapped[str] = mapped_column(String(512))
    original_filename: Mapped[str | None] = mapped_column(String(512))
    source_url: Mapped[str | None] = mapped_column(Text)
    file_type: Mapped[FileType] = mapped_column(str_enum(FileType, "file_type"), index=True)
    mime_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    content_hash: Mapped[str] = mapped_column(CHAR(64))
    storage_key: Mapped[str | None] = mapped_column(String(1024))
    status: Mapped[DocumentStatus] = mapped_column(
        str_enum(DocumentStatus, "document_status"),
        default=DocumentStatus.QUEUED,
        server_default=DocumentStatus.QUEUED.value,
    )
    progress: Mapped[int] = mapped_column(SmallInteger, default=0, server_default="0")
    error_message: Mapped[str | None] = mapped_column(Text)
    language: Mapped[str | None] = mapped_column(String(8))
    page_count: Mapped[int | None] = mapped_column(Integer)
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", default=dict, server_default="{}")
    processed_at: Mapped[datetime | None]


class DocumentPage(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Per-page text and geometry, used by the PDF viewer and for OCR decisions."""

    __tablename__ = "document_pages"
    __table_args__ = (UniqueConstraint("document_id", "page_number"),)

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    page_number: Mapped[int] = mapped_column(Integer)
    width: Mapped[float | None] = mapped_column(Float)
    height: Mapped[float | None] = mapped_column(Float)
    text: Mapped[str] = mapped_column(Text, default="", server_default="")
    has_text_layer: Mapped[bool] = mapped_column(default=True)
    ocr_applied: Mapped[bool] = mapped_column(default=False, server_default=false())


class Chunk(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """A retrievable unit of text.

    ``workspace_id`` is denormalised from the document so the retrieval query can
    enforce access control with one indexed predicate, without an extra join.
    """

    __tablename__ = "chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
        Index("ix_chunks_workspace_id_level", "workspace_id", "level"),
        Index("ix_chunks_content_tsv", "content_tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("chunks.id", ondelete="CASCADE"), index=True
    )
    level: Mapped[ChunkLevel] = mapped_column(str_enum(ChunkLevel, "chunk_level"))
    chunk_type: Mapped[ChunkType] = mapped_column(
        str_enum(ChunkType, "chunk_type"), default=ChunkType.TEXT
    )
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    content_hash: Mapped[str] = mapped_column(CHAR(64), index=True)
    token_count: Mapped[int] = mapped_column(Integer)
    page_start: Mapped[int | None] = mapped_column(Integer)
    page_end: Mapped[int | None] = mapped_column(Integer)
    heading_path: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    # [{"page": 3, "x0": .., "y0": .., "x1": .., "y1": ..}, ...] in PDF points.
    bboxes: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    language: Mapped[str | None] = mapped_column(String(8))
    meta: Mapped[dict[str, Any]] = mapped_column("metadata", default=dict, server_default="{}")
    # NULL for parent chunks: only children are embedded and searched.
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    content_tsv: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(f"to_tsvector('{TSVECTOR_CONFIG}'::regconfig, content)", persisted=True),
    )
