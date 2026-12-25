"""Chunk search queries. Access control lives *in* each statement.

Every query requires that the asking user is a member of the (non-deleted)
workspace and that the document is not deleted. Even if a caller forgot its own
permission check, or passed another workspace's document ids as filters, these
queries could not return chunks the user is not allowed to read.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import ColumnElement, Text, exists, func, literal_column, select, text
from sqlalchemy.dialects.postgresql import TSQUERY
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    Chunk,
    ChunkLevel,
    ChunkType,
    Document,
    FileType,
    Workspace,
    WorkspaceMember,
)
from app.db.models.document import TSVECTOR_CONFIG
from app.services.retrieval.scope import SearchScope


@dataclass(frozen=True, slots=True)
class ChunkRow:
    """A child chunk with the document fields retrieval needs."""

    id: uuid.UUID
    document_id: uuid.UUID
    document_title: str
    file_type: FileType
    parent_id: uuid.UUID | None
    chunk_type: ChunkType
    content: str
    heading_path: list[str]
    page_start: int | None
    page_end: int | None
    bboxes: list[dict[str, Any]]
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_orm(cls, chunk: Chunk, title: str, file_type: FileType) -> ChunkRow:
        """Copy the fields retrieval needs out of an ORM row."""
        return cls(
            id=chunk.id,
            document_id=chunk.document_id,
            document_title=title,
            file_type=file_type,
            parent_id=chunk.parent_id,
            chunk_type=chunk.chunk_type,
            content=chunk.content,
            heading_path=list(chunk.heading_path or []),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            bboxes=list(chunk.bboxes or []),
            meta=dict(chunk.meta or {}),
        )


@dataclass(frozen=True, slots=True)
class DocumentRef:
    """A readable document in a search scope."""

    id: uuid.UUID
    title: str
    file_type: FileType


def access_conditions(scope: SearchScope) -> list[ColumnElement[bool]]:
    """WHERE clauses limiting chunks to what ``scope.user_id`` may read.

    For queries over ``Chunk`` joined to ``Document``. Queries over documents alone must use
    :func:`document_access_conditions`: these clauses name ``Chunk`` and would otherwise pull
    ``chunks`` into the FROM list as a cross join that leaves documents unscoped.
    """
    conditions = _access(Chunk.workspace_id, scope)
    if scope.document_ids:
        conditions.append(Chunk.document_id.in_(scope.document_ids))
    return conditions


def document_access_conditions(scope: SearchScope) -> list[ColumnElement[bool]]:
    """WHERE clauses limiting documents (queried without chunks) to what the user may read."""
    conditions = _access(Document.workspace_id, scope)
    if scope.document_ids:
        conditions.append(Document.id.in_(scope.document_ids))
    return conditions


def _access(workspace_column: Any, scope: SearchScope) -> list[ColumnElement[bool]]:
    """Workspace, membership and deletion checks plus the document filters of a scope."""
    conditions: list[ColumnElement[bool]] = [
        workspace_column == scope.workspace_id,
        Document.deleted_at.is_(None),
        exists().where(
            WorkspaceMember.workspace_id == workspace_column,
            WorkspaceMember.user_id == scope.user_id,
        ),
        exists().where(Workspace.id == workspace_column, Workspace.deleted_at.is_(None)),
    ]
    if scope.file_types:
        conditions.append(Document.file_type.in_(scope.file_types))
    if scope.uploaded_from is not None:
        conditions.append(Document.created_at >= scope.uploaded_from)
    if scope.uploaded_to is not None:
        conditions.append(Document.created_at <= scope.uploaded_to)
    return conditions


class ChunkSearchRepository:
    """Dense and keyword search over child chunks, plus hydration."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def dense_search(
        self,
        vector: Sequence[float],
        scope: SearchScope,
        *,
        limit: int,
        ef_search: int = 100,
        iterative_scan: bool = False,
    ) -> list[tuple[uuid.UUID, float]]:
        """Nearest children by cosine distance (HNSW). Returns ``(id, similarity)``."""
        # SET LOCAL lasts until the end of the current transaction only.
        await self._session.execute(text(f"SET LOCAL hnsw.ef_search = {int(ef_search)}"))
        if iterative_scan:
            # With selective filters an HNSW scan can otherwise return too few rows.
            await self._session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        distance = Chunk.embedding.cosine_distance(list(vector))
        stmt = (
            select(Chunk.id, distance.label("distance"))
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.level == ChunkLevel.CHILD,
                Chunk.embedding.is_not(None),
                *access_conditions(scope),
            )
            .order_by(distance)
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row.id, 1.0 - float(row.distance)) for row in rows]

    async def keyword_search(
        self, keywords: str, scope: SearchScope, *, limit: int
    ) -> list[tuple[uuid.UUID, float]]:
        """Full-text matches ranked by ``ts_rank_cd``. ``keywords`` is space-separated.

        ``plainto_tsquery`` tokenises exactly like the indexed ``tsvector`` (and
        escapes any operator characters); its ``&`` joins are then turned into ``|``
        so that passages matching only some of the words are found too.
        """
        if not keywords.strip():
            return []
        config: ColumnElement[Any] = literal_column(f"'{TSVECTOR_CONFIG}'::regconfig")
        query = func.replace(func.plainto_tsquery(config, keywords).cast(Text), " & ", " | ").cast(
            TSQUERY
        )
        rank = func.ts_rank_cd(Chunk.content_tsv, query, 32)
        stmt = (
            select(Chunk.id, rank.label("rank"))
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.level == ChunkLevel.CHILD,
                Chunk.content_tsv.op("@@")(query),
                *access_conditions(scope),
            )
            .order_by(rank.desc(), Chunk.id)
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        return [(row.id, float(row.rank)) for row in rows]

    async def load_children(
        self, ids: Sequence[uuid.UUID], scope: SearchScope
    ) -> dict[uuid.UUID, ChunkRow]:
        """Child chunks by id (access re-checked), keyed by id."""
        if not ids:
            return {}
        stmt = (
            select(Chunk, Document.title, Document.file_type)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id.in_(ids), Chunk.level == ChunkLevel.CHILD, *access_conditions(scope))
        )
        return {
            chunk.id: ChunkRow.from_orm(chunk, title, file_type)
            for chunk, title, file_type in (await self._session.execute(stmt)).all()
        }

    async def load_parent_texts(
        self, ids: Sequence[uuid.UUID], scope: SearchScope
    ) -> dict[uuid.UUID, str]:
        """Parent chunk contents by id (access re-checked)."""
        if not ids:
            return {}
        stmt = (
            select(Chunk.id, Chunk.content)
            .join(Document, Document.id == Chunk.document_id)
            .where(Chunk.id.in_(ids), Chunk.level == ChunkLevel.PARENT, *access_conditions(scope))
        )
        return {row.id: row.content for row in (await self._session.execute(stmt)).all()}

    async def list_documents(self, scope: SearchScope, *, limit: int = 100) -> list[DocumentRef]:
        """Documents with indexed content that the user may read, newest first."""
        stmt = (
            select(Document.id, Document.title, Document.file_type)
            .join(Chunk, Chunk.document_id == Document.id)
            .where(Chunk.level == ChunkLevel.PARENT, *access_conditions(scope))
            .group_by(Document.id, Document.title, Document.file_type, Document.created_at)
            .order_by(Document.created_at.desc(), Document.id)
            .limit(limit)
        )
        return [
            DocumentRef(row.id, row.title, row.file_type)
            for row in (await self._session.execute(stmt)).all()
        ]

    async def load_document_sections(
        self, document_id: uuid.UUID, scope: SearchScope
    ) -> list[ChunkRow]:
        """Every parent section of one document in reading order (access re-checked)."""
        stmt = (
            select(Chunk, Document.title, Document.file_type)
            .join(Document, Document.id == Chunk.document_id)
            .where(
                Chunk.document_id == document_id,
                Chunk.level == ChunkLevel.PARENT,
                *access_conditions(scope),
            )
            .order_by(Chunk.chunk_index)
        )
        return [
            ChunkRow.from_orm(chunk, title, file_type)
            for chunk, title, file_type in (await self._session.execute(stmt)).all()
        ]

    async def load_tables(
        self, scope: SearchScope, ids: Sequence[uuid.UUID] = (), *, limit: int = 20
    ) -> list[ChunkRow]:
        """Table chunks in scope (optionally only ``ids``), with their cell JSON."""
        conditions = [Chunk.level == ChunkLevel.CHILD, Chunk.chunk_type == ChunkType.TABLE]
        if ids:
            conditions.append(Chunk.id.in_(ids))
        stmt = (
            select(Chunk, Document.title, Document.file_type)
            .join(Document, Document.id == Chunk.document_id)
            .where(*conditions, *access_conditions(scope))
            .order_by(Chunk.document_id, Chunk.chunk_index)
            .limit(limit)
        )
        return [
            ChunkRow.from_orm(chunk, title, file_type)
            for chunk, title, file_type in (await self._session.execute(stmt)).all()
        ]
