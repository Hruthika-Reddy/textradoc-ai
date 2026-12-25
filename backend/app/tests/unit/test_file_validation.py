"""Upload validation: the extension must match the sniffed content."""

from __future__ import annotations

import io
import zipfile

import pytest

from app.core.errors import BadRequestError, UnsupportedMediaTypeError
from app.db.models import FileType
from app.services.file_validation import detect_file_type, safe_filename, title_from_filename


def zip_with(member: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(member, "<xml/>")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("filename", "data", "file_type"),
    [
        ("report.pdf", b"%PDF-1.7\n...", FileType.PDF),
        ("notes.TXT", b"plain text", FileType.TXT),
        ("readme.md", "# Título\n".encode(), FileType.MARKDOWN),
        ("memo.docx", zip_with("word/document.xml"), FileType.DOCX),
        ("deck.pptx", zip_with("ppt/presentation.xml"), FileType.PPTX),
    ],
)
def test_accepts_matching_content(filename: str, data: bytes, file_type: FileType) -> None:
    assert detect_file_type(filename, data).file_type is file_type


@pytest.mark.parametrize(
    ("filename", "data"),
    [
        ("malware.exe", b"MZ..."),
        ("fake.pdf", b"<html>not a pdf</html>"),
        ("fake.docx", zip_with("ppt/presentation.xml")),
        ("binary.txt", b"\x00\x01\x02"),
        ("archive.pptx", b"PK\x03\x04broken"),
    ],
)
def test_rejects_unsupported_or_disguised(filename: str, data: bytes) -> None:
    with pytest.raises(UnsupportedMediaTypeError):
        detect_file_type(filename, data)


def test_rejects_empty_file() -> None:
    with pytest.raises(BadRequestError):
        detect_file_type("empty.pdf", b"")


def test_filenames_are_sanitised() -> None:
    assert safe_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert safe_filename("C:\\Users\\me\\Q3 report.pdf") == "Q3 report.pdf"
    assert title_from_filename("q3_financial_report.pdf") == "q3 financial report"


def test_csv_files_are_accepted_in_utf8_and_windows_encoding() -> None:
    utf8 = detect_file_type("sales.csv", "Product,Price\nCafé,3\n".encode())
    assert utf8.file_type is FileType.CSV and utf8.mime_type.startswith("text/csv")
    cp1252 = detect_file_type("Sales.CSV", "Product;Price\nCafé;3\n".encode("cp1252"))
    assert cp1252.file_type is FileType.CSV
    with pytest.raises(UnsupportedMediaTypeError):
        detect_file_type("sales.csv", b"%PDF-1.7 not a csv")
    with pytest.raises(UnsupportedMediaTypeError):
        detect_file_type("sales.csv", b"a,b\x00\x00\x01")
