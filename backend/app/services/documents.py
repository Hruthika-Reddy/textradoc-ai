"""Document library: upload, URL import, listing, deletion and reprocessing."""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    UnsupportedMediaTypeError,
)
from app.db.base import utcnow
from app.db.models import Document, DocumentStatus, FileType, User, WorkspaceRole
from app.repositories.documents import TERMINAL_STATUSES, DocumentRepository
from app.services.access import WorkspaceAccess
from app.services.file_validation import (
    MIME_TYPES,
    STORAGE_EXTENSIONS,
    DetectedFile,
    detect_file_type,
    safe_filename,
    sniff_file_type,
    title_from_filename,
)
from app.services.ingestion.queue import IngestionQueue
from app.services.progress import ProgressBroker, ProgressEvent
from app.services.storage import Storage, document_key
from app.services.url_fetcher import fetch_url

logger = logging.getLogger(__name__)

ENQUEUE_FAILURE = "Could not queue this document for processing. Use 'Reprocess' to try again."

_URL_CONTENT_TYPES: dict[str, FileType] = {
    "text/html": FileType.URL,
    "application/xhtml+xml": FileType.URL,
    "application/pdf": FileType.PDF,
    "text/plain": FileType.TXT,
    "text/markdown": FileType.MARKDOWN,
    "text/csv": FileType.CSV,
}


@dataclass(frozen=True, slots=True)
class IncomingFile:
    """An uploaded file, already read into memory (size-checked by the route)."""

    filename: str
    data: bytes


@dataclass(frozen=True, slots=True)
class UploadOutcome:
    """The resulting document, and whether identical content already existed."""

    document: Document
    duplicate: bool


@dataclass(frozen=True, slots=True)
class DocumentPage:
    """One page of a document listing."""

    items: list[Document]
    total: int


@dataclass(frozen=True, slots=True)
class _NewDocument:
    filename: str | None
    title: str
    detected: DetectedFile
    data: bytes
    source_url: str | None = None


class DocumentService:
    """All document operations, each starting with a workspace role check."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        storage: Storage,
        queue: IngestionQueue,
        broker: ProgressBroker,
    ) -> None:
        self._session = session
        self._settings = settings
        self._storage = storage
        self._queue = queue
        self._broker = broker
        self._documents = DocumentRepository(session)
        self._access = WorkspaceAccess(session)

    # -- create -----------------------------------------------------------------
    async def upload_files(
        self, workspace_id: uuid.UUID, user: User, files: list[IncomingFile]
    ) -> list[UploadOutcome]:
        """Validate every file first (all-or-nothing), then store and queue the new ones.

        Raises:
            BadRequestError: no files, or too many.
            UnsupportedMediaTypeError: a file's type is not allowed or is disguised.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.EDITOR)
        if not files:
            raise BadRequestError("No files were uploaded.")
        if len(files) > self._settings.max_files_per_upload:
            raise BadRequestError(
                f"Upload at most {self._settings.max_files_per_upload} files at a time."
            )
        new_documents = [
            _NewDocument(
                filename=safe_filename(f.filename),
                title=title_from_filename(f.filename),
                detected=detect_file_type(f.filename, f.data),
                data=f.data,
            )
            for f in files
        ]
        return await self._create_all(workspace_id, user, new_documents)

    async def import_url(self, workspace_id: uuid.UUID, user: User, url: str) -> UploadOutcome:
        """Fetch a public web page (or PDF/text file) and ingest it.

        Raises:
            UnsafeUrlError, UrlFetchError: the URL is private/unreachable.
            UnsupportedMediaTypeError: the URL serves an unsupported content type.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.EDITOR)
        fetched = await fetch_url(
            url,
            timeout=self._settings.url_fetch_timeout_seconds,
            max_bytes=self._settings.url_max_bytes,
        )
        file_type = _URL_CONTENT_TYPES.get(fetched.content_type)
        if file_type is None:
            raise UnsupportedMediaTypeError(
                f"Pages of type '{fetched.content_type or 'unknown'}' cannot be imported."
            )
        if file_type is FileType.PDF and sniff_file_type(fetched.data) is not FileType.PDF:
            raise UnsupportedMediaTypeError("The URL claims to be a PDF but is not one.")
        if not fetched.data:
            raise BadRequestError("The page is empty.")

        parts = urlsplit(fetched.url)
        title = f"{parts.hostname or ''}{parts.path}".rstrip("/")[:512] or fetched.url[:512]
        outcomes = await self._create_all(
            workspace_id,
            user,
            [
                _NewDocument(
                    filename=None,
                    title=title,
                    detected=DetectedFile(file_type=file_type, mime_type=MIME_TYPES[file_type]),
                    data=fetched.data,
                    source_url=fetched.url,
                )
            ],
        )
        return outcomes[0]

    async def _create_all(
        self, workspace_id: uuid.UUID, user: User, items: list[_NewDocument]
    ) -> list[UploadOutcome]:
        outcomes: list[UploadOutcome] = []
        stored_keys: list[str] = []
        try:
            for item in items:
                content_hash = hashlib.sha256(item.data).hexdigest()
                existing = await self._documents.get_by_hash(workspace_id, content_hash)
                if existing is not None:
                    outcomes.append(UploadOutcome(existing, duplicate=True))
                    continue
                document_id = uuid.uuid4()
                key = document_key(
                    workspace_id, document_id, STORAGE_EXTENSIONS[item.detected.file_type]
                )
                await self._storage.put(key, item.data, content_type=item.detected.mime_type)
                stored_keys.append(key)
                document = Document(
                    id=document_id,
                    workspace_id=workspace_id,
                    uploaded_by_id=user.id,
                    title=item.title,
                    original_filename=item.filename,
                    source_url=item.source_url,
                    file_type=item.detected.file_type,
                    mime_type=item.detected.mime_type,
                    size_bytes=len(item.data),
                    content_hash=content_hash,
                    storage_key=key,
                    status=DocumentStatus.QUEUED,
                    progress=0,
                )
                self._documents.add(document)
                await self._session.flush()  # same file twice in one request -> duplicate
                outcomes.append(UploadOutcome(document, duplicate=False))
            await self._session.commit()
        except IntegrityError as exc:  # a concurrent upload of the same content won
            await self._session.rollback()
            await self._delete_blobs(stored_keys)
            raise ConflictError("This document is already being uploaded.") from exc
        except BaseException:
            await self._delete_blobs(stored_keys)
            raise

        for outcome in outcomes:
            if not outcome.duplicate:
                await self._schedule(outcome.document)
        return outcomes

    async def _delete_blobs(self, keys: list[str]) -> None:
        for key in keys:
            try:
                await self._storage.delete(key)
            except Exception:
                logger.warning("could not remove orphaned upload", extra={"key": key})

    async def _schedule(self, document: Document) -> None:
        """Queue ingestion after commit (so the worker can see the row)."""
        await self._broker.publish(
            ProgressEvent(document.workspace_id, document.id, document.status, document.progress)
        )
        try:
            await self._queue.enqueue(document.id)
        except Exception:
            logger.exception("enqueue failed", extra={"document_id": str(document.id)})
            document.status = DocumentStatus.FAILED
            document.error_message = ENQUEUE_FAILURE
            await self._session.commit()
            await self._broker.publish(
                ProgressEvent(
                    document.workspace_id, document.id, document.status, 0, ENQUEUE_FAILURE
                )
            )

    # -- read -------------------------------------------------------------------
    async def list_documents(
        self,
        workspace_id: uuid.UUID,
        user: User,
        *,
        status: DocumentStatus | None = None,
        file_type: FileType | None = None,
        search: str | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> DocumentPage:
        """A filtered, paginated listing."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        items, total = await self._documents.list_page(
            workspace_id,
            status=status,
            file_type=file_type,
            search=search.strip() if search else None,
            limit=limit,
            offset=offset,
        )
        return DocumentPage(items=items, total=total)

    async def get_document(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> Document:
        """One document, or ``NotFoundError``."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        return await self._get(workspace_id, document_id)

    async def read_original(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> tuple[Document, bytes]:
        """The document and its original bytes, for the preview endpoint."""
        document = await self.get_document(workspace_id, document_id, user)
        if document.storage_key is None:
            raise NotFoundError("The original file is not available.")
        return document, await self._storage.get(document.storage_key)

    async def in_progress(self, workspace_id: uuid.UUID, user: User) -> list[Document]:
        """Documents still processing (the SSE stream's initial snapshot).

        Ends the read transaction before returning: the stream that asks for this stays
        open for as long as the page does, and an open transaction would hold locks on
        ``documents`` all that time, blocking migrations and maintenance. (Objects stay
        readable: sessions are made with ``expire_on_commit=False``.)
        """
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        documents = await self._documents.list_in_progress(workspace_id)
        await self._session.commit()
        return documents

    # -- update -----------------------------------------------------------------
    async def reprocess(
        self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User
    ) -> Document:
        """Re-run ingestion (e.g. after a failure or a chunking change).

        Raises:
            ConflictError: the document is still being processed.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.EDITOR)
        document = await self._get(workspace_id, document_id)
        if document.status not in TERMINAL_STATUSES:
            raise ConflictError("This document is still being processed.")
        document.status = DocumentStatus.QUEUED
        document.progress = 0
        document.error_message = None
        await self._session.commit()
        await self._schedule(document)
        return document

    async def delete(self, workspace_id: uuid.UUID, document_id: uuid.UUID, user: User) -> None:
        """Soft-delete the document and drop its chunks, so it vanishes from search now.

        The original file is kept so an administrator can restore it.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.EDITOR)
        document = await self._get(workspace_id, document_id)
        document.deleted_at = utcnow()
        await self._documents.delete_derived_data(document.id)
        await self._session.commit()

    async def _get(self, workspace_id: uuid.UUID, document_id: uuid.UUID) -> Document:
        document = await self._documents.get(workspace_id, document_id)
        if document is None:
            raise NotFoundError("Document not found.")
        return document
