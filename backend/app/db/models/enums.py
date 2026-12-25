"""Enumerations persisted in the database (stored as their string values)."""

from enum import StrEnum


class WorkspaceRole(StrEnum):
    """Member role inside a workspace, from most to least privileged."""

    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class DocumentStatus(StrEnum):
    """Ingestion pipeline state, streamed to the UI."""

    QUEUED = "queued"
    PARSING = "parsing"
    OCR = "ocr"
    CHUNKING = "chunking"
    EMBEDDING = "embedding"
    READY = "ready"
    FAILED = "failed"


class FileType(StrEnum):
    """Supported source formats."""

    PDF = "pdf"
    DOCX = "docx"
    PPTX = "pptx"
    TXT = "txt"
    MARKDOWN = "md"
    URL = "url"
    CSV = "csv"


class ChunkType(StrEnum):
    """What a chunk holds."""

    TEXT = "text"
    TABLE = "table"
    IMAGE_CAPTION = "image_caption"


class ChunkLevel(StrEnum):
    """Parent chunks (sections) go to the LLM; child chunks are embedded and searched."""

    PARENT = "parent"
    CHILD = "child"


class MessageRole(StrEnum):
    """Author of a chat message."""

    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class InsightKind(StrEnum):
    """Generated artefacts attached to a document."""

    SUMMARY = "summary"
    TOPICS = "topics"
    ENTITIES = "entities"
    SUGGESTED_QUESTIONS = "suggested_questions"
    FLASHCARDS = "flashcards"
    QUIZ = "quiz"
    GLOSSARY = "glossary"
    MIND_MAP = "mind_map"


class QueryStatus(StrEnum):
    """Outcome of a logged query."""

    ANSWERED = "answered"
    NOT_FOUND = "not_found"
    ERROR = "error"
