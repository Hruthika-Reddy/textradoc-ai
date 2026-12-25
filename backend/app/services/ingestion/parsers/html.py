"""Web pages: boilerplate removal with trafilatura, then the Markdown parser."""

from __future__ import annotations

from app.services.ingestion.document_model import ParsedDocument
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.parsers.text import decode_text, parse_markdown


def parse_html(data: bytes, *, url: str | None = None) -> ParsedDocument:
    """Extract the main article content (no menus, ads or footers) as Markdown."""
    import trafilatura

    html = decode_text(data)
    markdown = trafilatura.extract(
        html,
        url=url,
        output_format="markdown",
        include_tables=True,
        include_links=False,
        include_images=False,
        favor_recall=True,
    )
    if not markdown or not markdown.strip():
        raise IngestionError("No readable article text was found on this page.")
    metadata = trafilatura.extract_metadata(html, default_url=url)
    title = metadata.title if metadata is not None else None
    return parse_markdown(markdown, title=title)
