"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from app.db.models.chat import ChatThread, Feedback, Message
from app.db.models.document import Chunk, Document, DocumentPage
from app.db.models.enums import (
    ChunkLevel,
    ChunkType,
    DocumentStatus,
    FileType,
    InsightKind,
    MessageRole,
    QueryStatus,
    WorkspaceRole,
)
from app.db.models.insight import DocumentInsight
from app.db.models.notes import PinnedNote
from app.db.models.observability import QueryLog
from app.db.models.study import FlashcardReview, PracticeAttempt, PracticeTest
from app.db.models.user import PasswordResetToken, RefreshToken, User
from app.db.models.workspace import Workspace, WorkspaceInvitation, WorkspaceMember

__all__ = [
    "ChatThread",
    "Chunk",
    "ChunkLevel",
    "ChunkType",
    "Document",
    "DocumentInsight",
    "DocumentPage",
    "DocumentStatus",
    "Feedback",
    "FileType",
    "FlashcardReview",
    "InsightKind",
    "Message",
    "MessageRole",
    "PasswordResetToken",
    "PinnedNote",
    "PracticeAttempt",
    "PracticeTest",
    "QueryLog",
    "QueryStatus",
    "RefreshToken",
    "User",
    "Workspace",
    "WorkspaceInvitation",
    "WorkspaceMember",
    "WorkspaceRole",
]
