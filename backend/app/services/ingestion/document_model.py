"""Format-independent representation every parser produces."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class BlockKind(StrEnum):
    """Structural role of a block of text."""

    HEADING = "heading"
    PARAGRAPH = "paragraph"
    TABLE = "table"
    CAPTION = "caption"


@dataclass(frozen=True, slots=True)
class BBox:
    """Rectangle on a page, in PDF points with a top-left origin (as PyMuPDF uses)."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float

    def to_dict(self) -> dict[str, Any]:
        """JSON form stored on chunks and used by the viewer's highlight overlay."""
        return {
            "page": self.page,
            "x0": round(self.x0, 2),
            "y0": round(self.y0, 2),
            "x1": round(self.x1, 2),
            "y1": round(self.y1, 2),
        }

    def contains_point(self, x: float, y: float) -> bool:
        """True if ``(x, y)`` lies inside the rectangle."""
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


@dataclass(slots=True)
class Block:
    """A heading, paragraph, table or caption, in reading order."""

    kind: BlockKind
    text: str
    page: int | None = None
    bbox: BBox | None = None
    level: int | None = None  # headings: 1 (top) .. 6
    rows: list[list[str]] | None = None  # tables: header row first
    caption: str | None = None  # tables: "Table 3: ..."


@dataclass(slots=True)
class PageInfo:
    """Per-page facts persisted to ``document_pages``."""

    number: int
    width: float | None
    height: float | None
    text: str
    has_text_layer: bool
    ocr_applied: bool = False


@dataclass(slots=True)
class ParsedDocument:
    """Parser output."""

    blocks: list[Block]
    pages: list[PageInfo] = field(default_factory=list)
    title: str | None = None
    ocr_pages: list[int] = field(default_factory=list)  # pages with no text layer
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """All block text, for language detection and sanity checks."""
        return "\n".join(block.text for block in self.blocks if block.text)


def table_to_markdown(rows: list[list[str]], caption: str | None = None) -> str:
    """Render a table as GitHub-flavoured Markdown (what the LLM sees)."""
    if not rows:
        return caption or ""
    width = max(len(row) for row in rows)

    def fmt(row: list[str]) -> str:
        cells = [(cell or "").replace("|", "\\|").replace("\n", " ").strip() for cell in row]
        cells += [""] * (width - len(cells))
        return "| " + " | ".join(cells) + " |"

    lines = [fmt(rows[0]), "| " + " | ".join(["---"] * width) + " |"]
    lines += [fmt(row) for row in rows[1:]]
    table = "\n".join(lines)
    return f"{caption}\n\n{table}" if caption else table


def block_text(block: Block) -> str:
    """The text a block contributes to a chunk."""
    if block.kind is BlockKind.TABLE and block.rows is not None:
        return table_to_markdown(block.rows, block.caption)
    return block.text
