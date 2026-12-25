"""Parser registry. Heavy parsing libraries are imported only when needed."""

from __future__ import annotations

from app.db.models import FileType
from app.services.ingestion.document_model import ParsedDocument


def parse_document(
    file_type: FileType, data: bytes, source_url: str | None = None
) -> ParsedDocument:
    """Dispatch to the parser for ``file_type``. CPU-bound: run in a worker thread."""
    if file_type is FileType.PDF:
        from app.services.ingestion.parsers.pdf import parse_pdf

        return parse_pdf(data)
    if file_type is FileType.DOCX:
        from app.services.ingestion.parsers.office import parse_docx

        return parse_docx(data)
    if file_type is FileType.PPTX:
        from app.services.ingestion.parsers.office import parse_pptx

        return parse_pptx(data)
    if file_type is FileType.CSV:
        from app.services.ingestion.parsers.csv_table import parse_csv

        return parse_csv(data)
    if file_type is FileType.URL:
        from app.services.ingestion.parsers.html import parse_html

        return parse_html(data, url=source_url)

    from app.services.ingestion.parsers.text import parse_markdown, parse_text

    if file_type is FileType.MARKDOWN:
        return parse_markdown(data)
    return parse_text(data)
