"""Demo data: an account, a workspace and sample documents.

Everything goes through the normal services (registration, upload, ingestion queue), so
the seed obeys the same rules as the app. Running it again is safe: existing items are
reused and failed documents are re-queued.
"""

from __future__ import annotations

import logging
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import anyio
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.models import Document, DocumentStatus, User, WorkspaceRole
from app.repositories.documents import TERMINAL_STATUSES, DocumentRepository
from app.repositories.users import UserRepository
from app.repositories.workspaces import WorkspaceRepository
from app.schemas.auth import NewPassword
from app.services.auth import AuthService
from app.services.documents import DocumentService, IncomingFile
from app.services.email import EmailSender
from app.services.ingestion.queue import IngestionQueue
from app.services.progress import ProgressBroker
from app.services.storage import Storage

logger = logging.getLogger(__name__)

SEED_DIR = Path(__file__).resolve().parents[1] / "seed"
DEFAULT_EMAIL = "demo@example.com"
DEFAULT_WORKSPACE = "Demo workspace"

SessionFactory = Callable[[], AsyncSession]
Sleep = Callable[[float], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class SeedOptions:
    """What to create. ``password`` None means: generate one for a new account."""

    email: str = DEFAULT_EMAIL
    password: str | None = None
    full_name: str = "Demo User"
    workspace_name: str = DEFAULT_WORKSPACE
    wait_seconds: float = 900.0


@dataclass(slots=True)
class SeedReport:
    """What the seed did, for the operator."""

    email: str = ""
    account_created: bool = False
    generated_password: str | None = None
    workspace_id: uuid.UUID | None = None
    workspace_url: str = ""
    documents: dict[str, DocumentStatus] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        """Human-readable summary."""
        out = [f"Account: {self.email} ({'created' if self.account_created else 'existing'})"]
        if self.generated_password:
            out.append(
                f"Password (shown once, change it after signing in): {self.generated_password}"
            )
        out.append(f"Workspace: {self.workspace_id}")
        if self.workspace_url:
            out.append(f"Open: {self.workspace_url}")
        out.extend(f"  {name}: {status.value}" for name, status in self.documents.items())
        out.extend(self.notes)
        return out


@dataclass(frozen=True, slots=True)
class SeedContent:
    """The sample files."""

    files: list[IncomingFile]

    @classmethod
    def load(cls, directory: Path = SEED_DIR) -> SeedContent:
        files = [
            IncomingFile(filename=path.name, data=path.read_bytes())
            for path in sorted((directory / "documents").iterdir())
            if path.is_file()
        ]
        return cls(files=files)


def generate_password() -> str:
    """A random password that satisfies the sign-up rules (letters and a digit)."""
    return f"Demo-{secrets.token_urlsafe(12)}-{secrets.randbelow(90) + 10}"


class DemoSeeder:
    """Creates the demo content through the regular services."""

    def __init__(
        self,
        sessions: SessionFactory,
        settings: Settings,
        *,
        storage: Storage,
        ingestion_queue: IngestionQueue,
        broker: ProgressBroker,
        email_sender: EmailSender,
        content: SeedContent | None = None,
        sleep: Sleep = anyio.sleep,
        poll_seconds: float = 3.0,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._storage = storage
        self._ingestion_queue = ingestion_queue
        self._broker = broker
        self._email_sender = email_sender
        self._content = content or SeedContent.load()
        self._sleep = sleep
        self._poll_seconds = poll_seconds

    async def run(self, options: SeedOptions) -> SeedReport:
        """Seed (or top up) the demo data and describe what happened."""
        report = SeedReport(email=options.email.strip().lower())
        user = await self._account(options, report)
        workspace_id = await self._workspace(
            user, options.workspace_name, use_personal=report.account_created
        )
        report.workspace_id = workspace_id
        report.workspace_url = (
            f"{self._settings.frontend_url.rstrip('/')}/w/{workspace_id}/dashboard"
        )
        documents = await self._documents(workspace_id, user)
        if options.wait_seconds > 0:
            await self._wait_until_processed(list(documents.values()), options.wait_seconds)
        statuses = await self._statuses(documents)
        report.documents = statuses

        if any(status is DocumentStatus.FAILED for status in statuses.values()):
            report.notes.append(
                "Some documents failed to process; see the worker logs, then run the seed "
                "again to retry them."
            )
        elif not all(status is DocumentStatus.READY for status in statuses.values()):
            report.notes.append(
                "Documents are still processing (is the worker running? the first run "
                "downloads the embedding model)."
            )
        return report

    # --- steps -----------------------------------------------------------------------
    async def _account(self, options: SeedOptions, report: SeedReport) -> User:
        async with self._sessions() as session:
            user = await UserRepository(session).get_by_email(report.email)
            if user is None:
                password = options.password or generate_password()
                try:
                    TypeAdapter(NewPassword).validate_python(password)
                except ValidationError as exc:
                    raise ValueError(
                        "The password needs 8+ characters with a letter and a digit."
                    ) from exc
                auth = AuthService(session, self._settings, self._email_sender)
                user = await auth.register(
                    email=report.email, password=password, full_name=options.full_name
                )
                report.account_created = True
                if options.password is None:
                    report.generated_password = password
            elif options.password is not None:
                report.notes.append("The account already existed; its password was not changed.")
            return user

    async def _workspace(self, user: User, name: str, *, use_personal: bool) -> uuid.UUID:
        """The demo workspace. A new account's personal workspace becomes it, so signing
        in lands on the sample documents rather than an empty workspace."""
        description = "Sample documents created by the seed script."
        async with self._sessions() as session:
            repo = WorkspaceRepository(session)
            owned = [
                w for w, role in await repo.list_for_user(user.id) if role is WorkspaceRole.OWNER
            ]
            for workspace in owned:
                if workspace.name == name:
                    return workspace.id
            if use_personal and len(owned) == 1:
                workspace = owned[0]
                workspace.name, workspace.description = name, description
            else:
                workspace = await repo.create_with_owner(
                    name=name, owner_id=user.id, description=description
                )
            await session.commit()
            return workspace.id

    async def _documents(self, workspace_id: uuid.UUID, user: User) -> dict[str, uuid.UUID]:
        """Upload the sample files (duplicates are reused); re-queue failed ones."""
        async with self._sessions() as session:
            service = self._document_service(session)
            outcomes = await service.upload_files(workspace_id, user, self._content.files)
            documents: dict[str, uuid.UUID] = {}
            for incoming, outcome in zip(self._content.files, outcomes, strict=True):
                document: Document = outcome.document
                documents[incoming.filename] = document.id
                if outcome.duplicate and document.status is DocumentStatus.FAILED:
                    await service.reprocess(workspace_id, document.id, user)
            return documents

    async def _wait_until_processed(
        self, document_ids: Sequence[uuid.UUID], limit_seconds: float
    ) -> None:
        deadline = time.monotonic() + limit_seconds
        last_count = -1
        while True:
            async with self._sessions() as session:
                repo = DocumentRepository(session)
                pending = [
                    doc_id
                    for doc_id in document_ids
                    if (doc := await repo.get_by_id(doc_id)) is not None
                    and doc.status not in TERMINAL_STATUSES
                ]
            if not pending or time.monotonic() >= deadline:
                return
            if len(pending) != last_count:
                last_count = len(pending)
                logger.info("waiting for %d document(s) to finish processing", last_count)
            await self._sleep(self._poll_seconds)

    async def _statuses(self, documents: dict[str, uuid.UUID]) -> dict[str, DocumentStatus]:
        async with self._sessions() as session:
            repo = DocumentRepository(session)
            statuses: dict[str, DocumentStatus] = {}
            for name, doc_id in documents.items():
                document = await repo.get_by_id(doc_id)
                statuses[name] = document.status if document else DocumentStatus.FAILED
            return statuses

    def _document_service(self, session: AsyncSession) -> DocumentService:
        return DocumentService(
            session, self._settings, self._storage, self._ingestion_queue, self._broker
        )
