"""Upload validation by extension *and* content (magic bytes).

The client-supplied MIME type is ignored: browsers report ``.md`` files as anything
from ``text/markdown`` to ``application/octet-stream``, and an attacker can send any
value. What decides is the file's actual bytes, which must agree with its extension.
"""

from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import PurePosixPath

from app.core.errors import BadRequestError, UnsupportedMediaTypeError
from app.db.models import FileType

EXTENSIONS: dict[str, FileType] = {
    ".pdf": FileType.PDF,
    ".docx": FileType.DOCX,
    ".pptx": FileType.PPTX,
    ".txt": FileType.TXT,
    ".md": FileType.MARKDOWN,
    ".markdown": FileType.MARKDOWN,
    ".csv": FileType.CSV,
}

MIME_TYPES: dict[FileType, str] = {
    FileType.PDF: "application/pdf",
    FileType.DOCX: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    FileType.PPTX: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    FileType.TXT: "text/plain; charset=utf-8",
    FileType.MARKDOWN: "text/markdown; charset=utf-8",
    FileType.URL: "text/html; charset=utf-8",
    FileType.CSV: "text/csv; charset=utf-8",
}

STORAGE_EXTENSIONS: dict[FileType, str] = {
    FileType.PDF: ".pdf",
    FileType.DOCX: ".docx",
    FileType.PPTX: ".pptx",
    FileType.TXT: ".txt",
    FileType.MARKDOWN: ".md",
    FileType.URL: ".html",
    FileType.CSV: ".csv",
}

_TEXT_TYPES = frozenset({FileType.TXT, FileType.MARKDOWN, FileType.CSV})
_SNIFF_BYTES = 8192


@dataclass(frozen=True, slots=True)
class DetectedFile:
    """A validated upload."""

    file_type: FileType
    mime_type: str


def safe_filename(filename: str) -> str:
    """Strip any directory components (``C:\\x\\a.pdf``, ``../../a.pdf``)."""
    name = PurePosixPath(filename.replace("\\", "/")).name.strip()
    return name[:255] or "untitled"


def title_from_filename(filename: str) -> str:
    """A readable default title: the file name without its extension."""
    stem = PurePosixPath(safe_filename(filename)).stem
    return (stem.replace("_", " ").strip() or "Untitled")[:512]


def looks_like_text(data: bytes) -> bool:
    """UTF-8 decodable and free of NUL bytes (a strong binary signal)."""
    head = data[:_SNIFF_BYTES]
    if b"\x00" in head:
        return False
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return True


def sniff_file_type(data: bytes) -> FileType | None:
    """Identify a file from its content. Text is reported as ``TXT``."""
    if data.startswith(b"%PDF-"):
        return FileType.PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return None
        if "word/document.xml" in names:
            return FileType.DOCX
        if "ppt/presentation.xml" in names:
            return FileType.PPTX
        return None
    if looks_like_text(data):
        return FileType.TXT
    return None


def detect_file_type(filename: str, data: bytes) -> DetectedFile:
    """Validate an upload and return its canonical type.

    Raises:
        UnsupportedMediaTypeError: unknown extension, or content that does not match it.
        BadRequestError: the file is empty.
    """
    extension = PurePosixPath(safe_filename(filename)).suffix.lower()
    expected = EXTENSIONS.get(extension)
    if expected is None:
        allowed = ", ".join(sorted(EXTENSIONS))
        raise UnsupportedMediaTypeError(
            f"'{safe_filename(filename)}' is not a supported file type. Allowed: {allowed}."
        )
    if not data:
        raise BadRequestError(f"'{safe_filename(filename)}' is empty.")

    actual = sniff_file_type(data)
    matches = actual == expected or (expected in _TEXT_TYPES and actual == FileType.TXT)
    # Older Excel saves CSV in the Windows code page, not UTF-8: still text, no NULs.
    if expected is FileType.CSV and actual is None:
        matches = b"\x00" not in data[:_SNIFF_BYTES]
    if not matches:
        raise UnsupportedMediaTypeError(
            f"The content of '{safe_filename(filename)}' does not match its extension."
        )
    return DetectedFile(file_type=expected, mime_type=MIME_TYPES[expected])
