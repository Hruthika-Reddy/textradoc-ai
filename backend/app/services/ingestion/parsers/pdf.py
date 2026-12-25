"""PDF: PyMuPDF for text with coordinates, pdfplumber for tables.

Headings are inferred from font size relative to the body text, since most PDFs
carry no structural tags. Repeated running headers/footers and bare page numbers
are dropped so they do not pollute chunks.
"""

from __future__ import annotations

import io
import logging
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.services.ingestion.document_model import BBox, Block, BlockKind, PageInfo, ParsedDocument
from app.services.ingestion.errors import IngestionError

logger = logging.getLogger(__name__)

MIN_TEXT_CHARS = 25  # less than this on a page => treat as scanned
HEADING_SIZE_RATIO = 1.15
MAX_HEADING_LEVELS = 4
CAPTION_GAP_POINTS = 40.0
MARGIN_RATIO = 0.08  # top/bottom band where running headers and footers live

_CAPTION = re.compile(r"^(table|tab\.|figure|fig\.)\s*[\dIVX]+", re.IGNORECASE)
_FIGURE = re.compile(r"^(figure|fig\.)\s*[\dIVX]+", re.IGNORECASE)
_PAGE_NUMBER = re.compile(r"^(page\s*)?\d{1,4}(\s*(of|/)\s*\d{1,4})?$", re.IGNORECASE)
_BOLD_FLAG = 16


@dataclass(slots=True)
class _TextBlock:
    bbox: BBox
    text: str
    max_size: float
    bold: bool
    line_count: int


def _join_lines(lines: list[str]) -> str:
    """Join wrapped lines, repairing words hyphenated across a line break."""
    out = ""
    for line in lines:
        if out.endswith("-") and line[:1].islower():
            out = out[:-1] + line
        else:
            out = f"{out} {line}" if out else line
    return out.strip()


def _extract_text(
    doc: Any,
) -> tuple[dict[int, list[_TextBlock]], list[PageInfo], list[int], Counter[float]]:
    by_page: dict[int, list[_TextBlock]] = {}
    pages: list[PageInfo] = []
    ocr_pages: list[int] = []
    size_weights: Counter[float] = Counter()

    for number, page in enumerate(doc, start=1):
        blocks: list[_TextBlock] = []
        for raw in page.get_text("dict")["blocks"]:
            if raw.get("type") != 0:
                continue
            lines: list[str] = []
            sizes: list[float] = []
            bold = True
            for line in raw["lines"]:
                spans = [s for s in line["spans"] if s["text"].strip()]
                if not spans:
                    continue
                lines.append("".join(s["text"] for s in line["spans"]).strip())
                for span in spans:
                    size = round(float(span["size"]), 1)
                    sizes.append(size)
                    size_weights[size] += len(span["text"])
                    bold = bold and (
                        bool(span["flags"] & _BOLD_FLAG) or "bold" in span["font"].lower()
                    )
            text = _join_lines(lines)
            if not text:
                continue
            x0, y0, x1, y1 = raw["bbox"]
            blocks.append(
                _TextBlock(BBox(number, x0, y0, x1, y1), text, max(sizes), bold, len(lines))
            )
        page_text = "\n".join(b.text for b in blocks)
        has_text = len(page_text.strip()) >= MIN_TEXT_CHARS
        if not has_text and page.get_images(full=False):
            ocr_pages.append(number)
        by_page[number] = blocks
        pages.append(
            PageInfo(number, float(page.rect.width), float(page.rect.height), page_text, has_text)
        )
    return by_page, pages, ocr_pages, size_weights


def _drop_running_headers(by_page: dict[int, list[_TextBlock]], pages: list[PageInfo]) -> None:
    """Remove page numbers and text repeated in the margins of most pages."""
    heights = {p.number: p.height or 0.0 for p in pages}

    def in_margin(block: _TextBlock) -> bool:
        height = heights.get(block.bbox.page, 0.0)
        return height > 0 and (
            block.bbox.y1 <= height * MARGIN_RATIO or block.bbox.y0 >= height * (1 - MARGIN_RATIO)
        )

    def key(block: _TextBlock) -> str:
        return re.sub(r"\d+", "#", block.text.lower()).strip()

    counts = Counter(key(b) for blocks in by_page.values() for b in blocks if in_margin(b))
    threshold = max(3, len(pages) // 2)
    repeated = {text for text, count in counts.items() if count >= threshold}
    for number, blocks in by_page.items():
        by_page[number] = [
            b
            for b in blocks
            if not (in_margin(b) and (key(b) in repeated or _PAGE_NUMBER.match(b.text.strip())))
        ]


def _heading_levels(by_page: dict[int, list[_TextBlock]], body_size: float) -> dict[float, int]:
    candidate_sizes = {
        b.max_size
        for blocks in by_page.values()
        for b in blocks
        if b.max_size >= body_size * HEADING_SIZE_RATIO and len(b.text) <= 200
    }
    ranked = sorted(candidate_sizes, reverse=True)[:MAX_HEADING_LEVELS]
    return {size: level for level, size in enumerate(ranked, start=1)}


def _classify(block: _TextBlock, body_size: float, levels: dict[float, int]) -> Block:
    text = block.text
    short = len(text) <= 200 and block.line_count <= 3
    if short and block.max_size in levels:
        return Block(
            BlockKind.HEADING, text, block.bbox.page, block.bbox, level=levels[block.max_size]
        )
    looks_like_bold_heading = (
        block.bold
        and block.line_count == 1
        and len(text) <= 120
        and not text.endswith((".", ",", ":", ";"))
        and block.max_size >= body_size - 0.5
    )
    if looks_like_bold_heading:
        level = min(len(levels) + 1, 6)
        return Block(BlockKind.HEADING, text, block.bbox.page, block.bbox, level=level)
    if _FIGURE.match(text):
        return Block(BlockKind.CAPTION, text, block.bbox.page, block.bbox)
    return Block(BlockKind.PARAGRAPH, text, block.bbox.page, block.bbox)


def _extract_tables(data: bytes) -> dict[int, list[Block]]:
    import pdfplumber

    tables: dict[int, list[Block]] = {}
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for number, page in enumerate(pdf.pages, start=1):
                for table in page.find_tables():
                    rows = [[(cell or "").strip() for cell in row] for row in table.extract()]
                    rows = [row for row in rows if any(row)]
                    if len(rows) < 2 or max(len(row) for row in rows) < 2:
                        continue
                    x0, top, x1, bottom = table.bbox
                    tables.setdefault(number, []).append(
                        Block(
                            BlockKind.TABLE,
                            "",
                            page=number,
                            bbox=BBox(number, x0, top, x1, bottom),
                            rows=rows,
                        )
                    )
    except Exception:  # tables are a bonus; never fail the document over them
        logger.warning("pdf table extraction failed", exc_info=True)
    return tables


def _attach_captions(tables: list[Block], blocks: list[_TextBlock]) -> list[_TextBlock]:
    """Give each table the closest 'Table N' line directly above or below it."""
    remaining = list(blocks)
    for table in tables:
        assert table.bbox is not None  # noqa: S101 - set by _extract_tables
        best: tuple[float, _TextBlock] | None = None
        for block in remaining:
            if not _CAPTION.match(block.text):
                continue
            above = table.bbox.y0 - block.bbox.y1
            below = block.bbox.y0 - table.bbox.y1
            gap = above if 0 <= above <= CAPTION_GAP_POINTS else below
            if 0 <= gap <= CAPTION_GAP_POINTS and (best is None or gap < best[0]):
                best = (gap, block)
        if best is not None:
            table.caption = best[1].text
            table.text = best[1].text
            remaining.remove(best[1])
    return remaining


def _assemble_page(
    text_blocks: list[_TextBlock],
    tables: list[Block],
    body_size: float,
    levels: dict[float, int],
) -> list[Block]:
    def inside_table(block: _TextBlock) -> bool:
        cx = (block.bbox.x0 + block.bbox.x1) / 2
        cy = (block.bbox.y0 + block.bbox.y1) / 2
        return any(t.bbox is not None and t.bbox.contains_point(cx, cy) for t in tables)

    text_blocks = [b for b in text_blocks if not inside_table(b)]
    text_blocks = _attach_captions(tables, text_blocks)

    pending = sorted(tables, key=lambda t: t.bbox.y0 if t.bbox else 0.0)
    out: list[Block] = []
    for block in text_blocks:  # PyMuPDF's native order follows the content stream
        while pending and pending[0].bbox is not None and pending[0].bbox.y0 < block.bbox.y0:
            out.append(pending.pop(0))
        out.append(_classify(block, body_size, levels))
    out.extend(pending)
    return out


def parse_pdf(data: bytes) -> ParsedDocument:
    """Parse a PDF into structured blocks; scanned pages are listed in ``ocr_pages``."""
    import fitz

    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise IngestionError("This PDF could not be opened. Is it corrupted?") from exc
    with doc:
        if doc.needs_pass:
            raise IngestionError(
                "This PDF is password-protected. Remove the password and upload it again."
            )
        by_page, pages, ocr_pages, size_weights = _extract_text(doc)
        title = ((doc.metadata or {}).get("title") or "").strip() or None

    _drop_running_headers(by_page, pages)
    body_size = size_weights.most_common(1)[0][0] if size_weights else 11.0
    levels = _heading_levels(by_page, body_size)
    tables = _extract_tables(data)

    blocks: list[Block] = []
    for page in pages:
        blocks.extend(
            _assemble_page(by_page[page.number], tables.get(page.number, []), body_size, levels)
        )
    return ParsedDocument(blocks=blocks, pages=pages, title=title, ocr_pages=ocr_pages)
