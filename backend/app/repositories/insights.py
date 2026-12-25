"""Document insights and the document text they are generated from."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import utcnow
from app.db.models import Chunk, ChunkLevel, DocumentInsight, InsightKind


class InsightRepository:
    """Upserts and listings. Callers check workspace access first."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_document(self, document_id: uuid.UUID) -> list[DocumentInsight]:
        """Insights of one document, by kind, newest first within a kind."""
        stmt = select(DocumentInsight).where(DocumentInsight.document_id == document_id)
        stmt = stmt.order_by(DocumentInsight.kind, DocumentInsight.updated_at.desc())
        return list((await self._session.scalars(stmt)).all())

    async def upsert(
        self,
        document_id: uuid.UUID,
        kind: InsightKind,
        language: str,
        content: dict[str, Any],
        model: str | None,
    ) -> None:
        """Insert or replace the (document, kind, language) insight."""
        stmt = insert(DocumentInsight).values(
            id=uuid.uuid4(),
            document_id=document_id,
            kind=kind,
            language=language,
            content=content,
            model=model,
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=["document_id", "kind", "language"],
            set_={
                "content": stmt.excluded.content,
                "model": stmt.excluded.model,
                "updated_at": utcnow(),
            },
        )
        await self._session.execute(stmt)

    async def section_texts(self, document_id: uuid.UUID) -> list[str]:
        """Parent sections of a document in reading order."""
        stmt = (
            select(Chunk.content)
            .where(Chunk.document_id == document_id, Chunk.level == ChunkLevel.PARENT)
            .order_by(Chunk.chunk_index)
        )
        return list((await self._session.scalars(stmt)).all())
