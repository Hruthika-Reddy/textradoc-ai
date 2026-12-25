"""Word (.docx) and PowerPoint (.pptx)."""

from __future__ import annotations

import io
import re
from collections.abc import Iterator
from typing import Any

from app.services.ingestion.document_model import Block, BlockKind, PageInfo, ParsedDocument
from app.services.ingestion.errors import IngestionError

_HEADING_STYLE = re.compile(r"^heading\s*(\d)$", re.IGNORECASE)
_EMU_PER_POINT = 12700


def _docx_heading_level(style_name: str) -> int | None:
    if style_name.lower() == "title":
        return 1
    match = _HEADING_STYLE.match(style_name)
    return min(int(match.group(1)), 6) if match else None


def parse_docx(data: bytes) -> ParsedDocument:
    """Body content in document order. Word has no fixed pages, so blocks have no page."""
    from docx import Document as load_docx  # noqa: N813 (it is a factory function)
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = load_docx(io.BytesIO(data))
    except Exception as exc:
        raise IngestionError("This Word file could not be opened. Is it corrupted?") from exc

    blocks: list[Block] = []
    for element in document.element.body.iterchildren():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "p":
            paragraph = Paragraph(element, document)
            text = paragraph.text.strip()
            if not text:
                continue
            style = paragraph.style.name if paragraph.style is not None else ""
            level = _docx_heading_level(style or "")
            if level is not None:
                blocks.append(Block(kind=BlockKind.HEADING, text=text, level=level))
            elif (style or "").lower() == "caption":
                blocks.append(Block(kind=BlockKind.CAPTION, text=text))
            else:
                blocks.append(Block(kind=BlockKind.PARAGRAPH, text=text))
        elif tag == "tbl":
            table = Table(element, document)
            rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
            caption = None
            if blocks and blocks[-1].kind is BlockKind.CAPTION:
                caption = blocks.pop().text
            blocks.append(
                Block(kind=BlockKind.TABLE, text=caption or "", rows=rows, caption=caption)
            )

    title = (document.core_properties.title or "").strip() or None
    return ParsedDocument(blocks=blocks, title=title)


def _iter_shapes(shapes: Any) -> Iterator[Any]:
    """Shapes in visual order (top-to-bottom, left-to-right), descending into groups."""
    ordered = sorted(shapes, key=lambda s: ((s.top or 0), (s.left or 0)))
    for shape in ordered:
        if getattr(shape, "shape_type", None) == 6 and hasattr(shape, "shapes"):  # group
            yield from _iter_shapes(shape.shapes)
        else:
            yield shape


def parse_pptx(data: bytes) -> ParsedDocument:
    """One page per slide. The slide title becomes a level-1 heading."""
    from pptx import Presentation

    try:
        presentation = Presentation(io.BytesIO(data))
    except Exception as exc:
        raise IngestionError("This PowerPoint file could not be opened. Is it corrupted?") from exc

    width = (presentation.slide_width or 0) / _EMU_PER_POINT or None
    height = (presentation.slide_height or 0) / _EMU_PER_POINT or None
    blocks: list[Block] = []
    pages: list[PageInfo] = []

    for number, slide in enumerate(presentation.slides, start=1):
        slide_blocks: list[Block] = []
        title_shape = slide.shapes.title
        title = title_shape.text_frame.text.strip() if title_shape is not None else ""
        slide_blocks.append(
            Block(kind=BlockKind.HEADING, text=title or f"Slide {number}", level=1, page=number)
        )
        for shape in _iter_shapes(slide.shapes):
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if getattr(shape, "has_table", False) and shape.has_table:
                rows = [[cell.text.strip() for cell in row.cells] for row in shape.table.rows]
                slide_blocks.append(Block(kind=BlockKind.TABLE, text="", rows=rows, page=number))
            elif getattr(shape, "has_text_frame", False) and shape.has_text_frame:
                text = shape.text_frame.text.strip()
                if text:
                    slide_blocks.append(Block(kind=BlockKind.PARAGRAPH, text=text, page=number))
        if slide.has_notes_slide:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                slide_blocks.append(
                    Block(kind=BlockKind.PARAGRAPH, text=f"Speaker notes: {notes}", page=number)
                )
        blocks.extend(slide_blocks)
        pages.append(
            PageInfo(
                number=number,
                width=width,
                height=height,
                text="\n".join(b.text for b in slide_blocks if b.text),
                has_text_layer=True,
            )
        )

    title = (presentation.core_properties.title or "").strip() or None
    return ParsedDocument(blocks=blocks, pages=pages, title=title)
