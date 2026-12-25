"""The ingestion pipeline: parse -> OCR -> chunk -> embed -> index.

Every stage commits its status (and publishes a progress event) so the UI can show
live progress. The final step replaces the document's pages and chunks in a single
transaction, so a reprocess never leaves a document half-indexed.
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from typing import Any

import anyio
from sqlalchemy import update

from app.core.errors import NotFoundError
from app.db.base import utcnow
from app.db.models import ChunkLevel, Document, DocumentStatus, FileType
from app.db.models.document import EMBEDDING_DIM
from app.db.session import Database
from app.repositories.documents import DocumentRepository
from app.services.chunking import ChunkDraft, StructureAwareChunker
from app.services.embeddings.base import EmbeddingProvider
from app.services.ingestion.document_model import ParsedDocument
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.ocr import OcrEngine, apply_ocr, ocr_pdf_pages
from app.services.ingestion.parsers import parse_document
from app.services.language import UNDETERMINED, detect_language
from app.services.progress import ProgressBroker, ProgressEvent
from app.services.storage import Storage

logger = logging.getLogger(__name__)

MAX_ERROR_LENGTH = 500


@dataclass(frozen=True, slots=True)
class _DocumentInfo:
    id: uuid.UUID
    workspace_id: uuid.UUID
    file_type: FileType
    storage_key: str | None
    source_url: str | None


class IngestionPipeline:
    """Processes one document end to end. Safe to re-run (idempotent replace)."""

    def __init__(
        self,
        *,
        database: Database,
        storage: Storage,
        embedder: EmbeddingProvider,
        broker: ProgressBroker,
        chunker: StructureAwareChunker,
        ocr: OcrEngine | None,
        ocr_dpi: int = 300,
        embed_batch_size: int = 32,
    ) -> None:
        self._db = database
        self._storage = storage
        self._embedder = embedder
        self._broker = broker
        self._chunker = chunker
        self._ocr = ocr
        self._ocr_dpi = ocr_dpi
        self._batch_size = embed_batch_size

    async def run(self, document_id: uuid.UUID) -> None:
        """Ingest a document.

        Raises:
            IngestionError: permanent problem with the document (not worth retrying).
            Exception: anything else is treated as transient by the caller.
        """
        info = await self._load(document_id)
        if info is None:
            logger.info(
                "document missing or deleted; skipping", extra={"document_id": str(document_id)}
            )
            return

        await self._update(info, DocumentStatus.PARSING, 5)
        data = await self._read_original(info)
        parsed = await anyio.to_thread.run_sync(
            parse_document, info.file_type, data, info.source_url
        )
        if parsed.ocr_pages:
            await self._run_ocr(info, data, parsed)
        if not parsed.text.strip():
            raise IngestionError("No readable text was found in this document.")

        await self._update(info, DocumentStatus.CHUNKING, 35)
        drafts = await anyio.to_thread.run_sync(self._chunker.chunk, parsed)
        children = [draft for draft in drafts if draft.level is ChunkLevel.CHILD]
        if not children:
            raise IngestionError("No text could be indexed from this document.")

        await self._update(info, DocumentStatus.EMBEDDING, 45)
        vectors = await self._embed(info, children)
        await self._persist(
            info, parsed, drafts, dict(zip((c.id for c in children), vectors, strict=True))
        )

    async def mark_failed(self, document_id: uuid.UUID, message: str) -> None:
        """Record a final failure with a user-facing reason."""
        info = await self._load(document_id)
        if info is not None:
            await self._update(info, DocumentStatus.FAILED, 0, error=message[:MAX_ERROR_LENGTH])

    async def mark_retrying(self, document_id: uuid.UUID, attempt: int, max_attempts: int) -> None:
        """Show that a transient error happened and another attempt is scheduled."""
        info = await self._load(document_id)
        if info is not None:
            message = f"Temporary problem; retrying ({attempt}/{max_attempts})."
            await self._update(info, DocumentStatus.QUEUED, 0, error=message)

    # -- stages -----------------------------------------------------------------
    async def _load(self, document_id: uuid.UUID) -> _DocumentInfo | None:
        async with self._db.session() as session:
            document = await DocumentRepository(session).get_by_id(document_id)
            if document is None or document.deleted_at is not None:
                return None
            return _DocumentInfo(
                id=document.id,
                workspace_id=document.workspace_id,
                file_type=document.file_type,
                storage_key=document.storage_key,
                source_url=document.source_url,
            )

    async def _read_original(self, info: _DocumentInfo) -> bytes:
        if info.storage_key is None:
            raise IngestionError("The original file is missing; please upload it again.")
        try:
            return await self._storage.get(info.storage_key)
        except NotFoundError as exc:
            raise IngestionError("The original file is missing; please upload it again.") from exc

    async def _run_ocr(self, info: _DocumentInfo, data: bytes, parsed: ParsedDocument) -> None:
        if self._ocr is None:
            parsed.warnings.append(
                f"{len(parsed.ocr_pages)} scanned page(s) were skipped because OCR is unavailable."
            )
            return
        await self._update(info, DocumentStatus.OCR, 15)
        engine = self._ocr
        results = await anyio.to_thread.run_sync(
            lambda: ocr_pdf_pages(data, parsed.ocr_pages, engine, dpi=self._ocr_dpi)
        )
        apply_ocr(parsed, results)

    async def _embed(self, info: _DocumentInfo, children: list[ChunkDraft]) -> list[list[float]]:
        vectors: list[list[float]] = []
        last_reported = 45
        for start in range(0, len(children), self._batch_size):
            batch = children[start : start + self._batch_size]
            batch_vectors = await self._embedder.embed_documents(
                [c.embedding_text() for c in batch]
            )
            if any(len(vector) != EMBEDDING_DIM for vector in batch_vectors):
                raise IngestionError(
                    "The embedding model's vector size does not match the index; "
                    "check EMBEDDING_PROVIDER/EMBEDDING_MODEL."
                )
            vectors.extend(batch_vectors)
            progress = 45 + int(45 * len(vectors) / len(children))
            if progress - last_reported >= 5:
                await self._update(info, DocumentStatus.EMBEDDING, progress)
                last_reported = progress
        return vectors

    async def _persist(
        self,
        info: _DocumentInfo,
        parsed: ParsedDocument,
        drafts: list[ChunkDraft],
        vectors: dict[uuid.UUID, list[float]],
    ) -> None:
        document_language = detect_language(parsed.text)
        rows = [
            self._chunk_row(info, draft, index, vectors.get(draft.id), document_language)
            for index, draft in enumerate(drafts)
        ]
        async with self._db.session() as session:
            repository = DocumentRepository(session)
            document = await repository.get_by_id(info.id)
            if document is None or document.deleted_at is not None:
                return  # deleted while we were working: discard the results
            await repository.delete_derived_data(info.id)
            await repository.insert_pages(
                [
                    {
                        "document_id": info.id,
                        "page_number": page.number,
                        "width": page.width,
                        "height": page.height,
                        "text": page.text,
                        "has_text_layer": page.has_text_layer,
                        "ocr_applied": page.ocr_applied,
                    }
                    for page in parsed.pages
                ]
            )
            # Parents first: children reference them through parent_id.
            await repository.insert_chunks([r for r in rows if r["level"] is ChunkLevel.PARENT])
            await repository.insert_chunks([r for r in rows if r["level"] is ChunkLevel.CHILD])
            self._mark_ready(document, parsed, drafts, document_language)
            await session.commit()
        await self._broker.publish(
            ProgressEvent(info.workspace_id, info.id, DocumentStatus.READY, 100)
        )
        logger.info(
            "document ingested",
            extra={"document_id": str(info.id), "chunks": len(drafts), "pages": len(parsed.pages)},
        )

    def _mark_ready(
        self,
        document: Document,
        parsed: ParsedDocument,
        drafts: list[ChunkDraft],
        language: str,
    ) -> None:
        children = sum(1 for d in drafts if d.level is ChunkLevel.CHILD)
        document.status = DocumentStatus.READY
        document.progress = 100
        document.error_message = None
        document.language = None if language == UNDETERMINED else language
        document.page_count = len(parsed.pages) or None
        document.processed_at = utcnow()
        document.meta = {
            **document.meta,
            "parsed_title": parsed.title,
            "warnings": parsed.warnings,
            "ocr_pages": parsed.ocr_pages,
            "chunk_counts": {"parents": len(drafts) - children, "children": children},
            "embedding_model": self._embedder.name,
        }

    @staticmethod
    def _chunk_row(
        info: _DocumentInfo,
        draft: ChunkDraft,
        index: int,
        embedding: list[float] | None,
        document_language: str,
    ) -> dict[str, Any]:
        language = detect_language(draft.content)
        if language == UNDETERMINED:
            language = document_language
        return {
            "id": draft.id,
            "document_id": info.id,
            "workspace_id": info.workspace_id,
            "parent_id": draft.parent_id,
            "level": draft.level,
            "chunk_type": draft.chunk_type,
            "chunk_index": index,
            "content": draft.content,
            "content_hash": hashlib.sha256(draft.content.encode()).hexdigest(),
            "token_count": draft.token_count,
            "page_start": draft.page_start,
            "page_end": draft.page_end,
            "heading_path": draft.heading_path,
            "bboxes": draft.bboxes,
            "language": None if language == UNDETERMINED else language,
            "meta": draft.meta,
            "embedding": embedding,
        }

    async def _update(
        self,
        info: _DocumentInfo,
        status: DocumentStatus,
        progress: int,
        *,
        error: str | None = None,
    ) -> None:
        async with self._db.session() as session:
            await session.execute(
                update(Document)
                .where(Document.id == info.id)
                .values(status=status, progress=progress, error_message=error, updated_at=utcnow())
            )
            await session.commit()
        await self._broker.publish(
            ProgressEvent(info.workspace_id, info.id, status, progress, error)
        )
