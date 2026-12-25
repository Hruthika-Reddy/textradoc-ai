"""Plain text and Markdown."""

from __future__ import annotations

import re

from app.services.ingestion.document_model import Block, BlockKind, ParsedDocument

_ATX_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
_FENCE = re.compile(r"^(```|~~~)")


def decode_text(data: bytes) -> str:
    """UTF-8 (with or without BOM); undecodable bytes become U+FFFD."""
    return data.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def parse_text(data: bytes) -> ParsedDocument:
    """Paragraphs are separated by blank lines; plain text has no headings."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", decode_text(data))]
    return ParsedDocument(blocks=[Block(kind=BlockKind.PARAGRAPH, text=p) for p in paragraphs if p])


def _split_table_row(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def parse_markdown(data: bytes | str, *, title: str | None = None) -> ParsedDocument:
    """Headings (``#``), pipe tables, fenced code and paragraphs."""
    text = data if isinstance(data, str) else decode_text(data)
    blocks: list[Block] = []
    paragraph: list[str] = []
    lines = text.split("\n")

    def flush_paragraph() -> None:
        joined = "\n".join(paragraph).strip()
        if joined:
            blocks.append(Block(kind=BlockKind.PARAGRAPH, text=joined))
        paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if _FENCE.match(stripped):  # keep code blocks verbatim, never parse inside them
            flush_paragraph()
            fence = stripped[:3]
            code = [line]
            i += 1
            while i < len(lines) and not lines[i].strip().startswith(fence):
                code.append(lines[i])
                i += 1
            code.append(lines[i] if i < len(lines) else fence)
            blocks.append(Block(kind=BlockKind.PARAGRAPH, text="\n".join(code)))
            i += 1
            continue

        heading = _ATX_HEADING.match(stripped)
        if heading:
            flush_paragraph()
            blocks.append(
                Block(kind=BlockKind.HEADING, text=heading.group(2), level=len(heading.group(1)))
            )
            i += 1
            continue

        is_table_start = (
            stripped.startswith("|")
            and i + 1 < len(lines)
            and _TABLE_SEPARATOR.match(lines[i + 1].strip())
        )
        if is_table_start:
            flush_paragraph()
            rows = [_split_table_row(stripped)]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(_split_table_row(lines[i]))
                i += 1
            caption = None
            if (
                blocks
                and blocks[-1].kind is BlockKind.PARAGRAPH
                and _looks_like_caption(blocks[-1].text)
            ):
                caption = blocks.pop().text
            blocks.append(
                Block(kind=BlockKind.TABLE, text=caption or "", rows=rows, caption=caption)
            )
            continue

        if stripped:
            paragraph.append(line)
        else:
            flush_paragraph()
        i += 1

    flush_paragraph()
    first_heading = next((b.text for b in blocks if b.kind is BlockKind.HEADING), None)
    return ParsedDocument(blocks=blocks, title=title or first_heading)


def _looks_like_caption(text: str) -> bool:
    return bool(re.match(r"^\**\s*(table|tab\.)\s*[\dIVX]+", text.strip(), re.IGNORECASE))
