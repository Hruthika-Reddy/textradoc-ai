"""Structure-aware, parent-child chunking.

1. Split the document into **sections** at headings; each section remembers its
   heading path (``["Annual Report", "Risks", "Credit risk"]``).
2. Each section becomes one or more **parent** chunks (up to ``parent_max_tokens``),
   split only at block boundaries. Parents are what the LLM reads.
3. Inside each parent, paragraphs are cut into sentence-aligned **child** windows of
   ~``chunk_size`` tokens with ``overlap_ratio`` overlap. Children are embedded and
   searched; a hit is expanded to its parent at answer time.
4. Tables are never split: each becomes one child chunk (with its caption), as do
   figure captions.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from app.db.models import ChunkLevel, ChunkType
from app.services.ingestion.document_model import (
    BBox,
    Block,
    BlockKind,
    ParsedDocument,
    block_text,
)
from app.services.tokenization import Tokenizer

# Sentence ends: Latin punctuation and the Devanagari danda (।, ॥).
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+")


@dataclass(frozen=True, slots=True)
class ChunkingConfig:
    """Sizes in tokens of the embedding model's tokenizer."""

    chunk_size: int = 500
    overlap_ratio: float = 0.15
    parent_max_tokens: int = 2000


@dataclass(slots=True)
class ChunkDraft:
    """A chunk ready to be embedded and stored."""

    level: ChunkLevel
    chunk_type: ChunkType
    content: str
    heading_path: list[str]
    token_count: int
    page_start: int | None
    page_end: int | None
    bboxes: list[dict[str, Any]]
    id: uuid.UUID = field(default_factory=uuid.uuid4)
    parent_id: uuid.UUID | None = None
    # Tables keep their cells as structured JSON ({"table": {"caption", "rows"}}) so
    # numeric questions can be computed instead of read off Markdown.
    meta: dict[str, Any] = field(default_factory=dict)

    def embedding_text(self) -> str:
        """Text sent to the embedder: the heading path adds context to short chunks."""
        if not self.heading_path:
            return self.content
        return f"{' > '.join(self.heading_path)}\n\n{self.content}"


@dataclass(slots=True)
class _Section:
    heading_path: list[str]
    blocks: list[Block]


@dataclass(slots=True)
class _Unit:
    """A sentence (or a piece of an over-long sentence) with its source location."""

    text: str
    tokens: int
    block_index: int
    page: int | None
    bbox: BBox | None


def _pages(blocks: list[Block]) -> tuple[int | None, int | None]:
    pages = [b.page for b in blocks if b.page is not None]
    return (min(pages), max(pages)) if pages else (None, None)


def _bboxes(boxes: Iterator[BBox | None]) -> list[dict[str, Any]]:
    seen: list[BBox] = []
    for box in boxes:
        if box is not None and box not in seen:
            seen.append(box)
    return [box.to_dict() for box in seen]


class StructureAwareChunker:
    """Turns a :class:`ParsedDocument` into parent and child :class:`ChunkDraft` s."""

    def __init__(self, tokenizer: Tokenizer, config: ChunkingConfig | None = None) -> None:
        self._tokenizer = tokenizer
        self._config = config or ChunkingConfig()
        self._overlap_tokens = int(self._config.chunk_size * self._config.overlap_ratio)

    def chunk(self, document: ParsedDocument) -> list[ChunkDraft]:
        """Chunks in reading order; each parent is immediately followed by its children."""
        drafts: list[ChunkDraft] = []
        root = [document.title] if document.title else []
        for section in self._sections(document.blocks, root):
            for group in self._split_section(section.blocks):
                parent = self._parent(section.heading_path, group)
                drafts.append(parent)
                drafts.extend(self._children(parent, section.heading_path, group))
        return drafts

    # -- sections ---------------------------------------------------------------
    @staticmethod
    def _sections(blocks: list[Block], root: list[str]) -> list[_Section]:
        sections: list[_Section] = []
        stack: list[tuple[int, str]] = []
        current = _Section(heading_path=list(root), blocks=[])
        for block in blocks:
            if block.kind is BlockKind.HEADING:
                if current.blocks:
                    sections.append(current)
                level = block.level or 1
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, block.text.strip()))
                titles = [title for _, title in stack]
                # The document title often *is* the first heading: don't repeat it.
                if root and titles and titles[0].casefold() == root[-1].casefold():
                    titles = titles[1:]
                path = [*root, *titles]
                current = _Section(heading_path=path, blocks=[])
            elif block_text(block).strip():
                current.blocks.append(block)
        if current.blocks:
            sections.append(current)
        return sections

    def _split_section(self, blocks: list[Block]) -> list[list[Block]]:
        groups: list[list[Block]] = []
        current: list[Block] = []
        tokens = 0
        for block in blocks:
            size = self._tokenizer.count(block_text(block))
            if current and tokens + size > self._config.parent_max_tokens:
                groups.append(current)
                current, tokens = [], 0
            current.append(block)
            tokens += size
        if current:
            groups.append(current)
        return groups

    # -- parents ----------------------------------------------------------------
    def _parent(self, heading_path: list[str], blocks: list[Block]) -> ChunkDraft:
        content = "\n\n".join(block_text(b) for b in blocks)
        page_start, page_end = _pages(blocks)
        return ChunkDraft(
            level=ChunkLevel.PARENT,
            chunk_type=ChunkType.TEXT,
            content=content,
            heading_path=heading_path,
            token_count=self._tokenizer.count(content),
            page_start=page_start,
            page_end=page_end,
            bboxes=_bboxes(b.bbox for b in blocks),
        )

    # -- children ---------------------------------------------------------------
    def _children(
        self, parent: ChunkDraft, heading_path: list[str], blocks: list[Block]
    ) -> list[ChunkDraft]:
        children: list[ChunkDraft] = []
        run: list[_Unit] = []  # consecutive prose, windowed together

        def flush_run() -> None:
            children.extend(self._window_chunks(parent, heading_path, run))
            run.clear()

        for index, block in enumerate(blocks):
            if block.kind in (BlockKind.TABLE, BlockKind.CAPTION):
                flush_run()
                chunk_type = (
                    ChunkType.TABLE if block.kind is BlockKind.TABLE else (ChunkType.IMAGE_CAPTION)
                )
                children.append(self._single(parent, heading_path, block, chunk_type))
            else:
                run.extend(self._units(block, index))
        flush_run()
        return children

    def _single(
        self, parent: ChunkDraft, heading_path: list[str], block: Block, chunk_type: ChunkType
    ) -> ChunkDraft:
        content = block_text(block)
        return ChunkDraft(
            level=ChunkLevel.CHILD,
            chunk_type=chunk_type,
            content=content,
            heading_path=heading_path,
            token_count=self._tokenizer.count(content),
            page_start=block.page,
            page_end=block.page,
            bboxes=_bboxes(iter([block.bbox])),
            parent_id=parent.id,
            meta=(
                {"table": {"caption": block.caption, "rows": block.rows}}
                if chunk_type is ChunkType.TABLE and block.rows
                else {}
            ),
        )

    def _units(self, block: Block, index: int) -> list[_Unit]:
        units: list[_Unit] = []
        for sentence in _SENTENCE_END.split(block.text.strip()):
            sentence = sentence.strip()
            if not sentence:
                continue
            for piece in self._split_oversized(sentence):
                units.append(
                    _Unit(piece, self._tokenizer.count(piece), index, block.page, block.bbox)
                )
        return units

    def _split_oversized(self, sentence: str) -> list[str]:
        """Cut a sentence longer than a whole chunk at word boundaries."""
        limit = self._config.chunk_size
        if self._tokenizer.count(sentence) <= limit:
            return [sentence]
        pieces: list[str] = []
        current: list[str] = []
        for word in sentence.split():
            candidate = " ".join([*current, word])
            if current and self._tokenizer.count(candidate) > limit:
                pieces.append(" ".join(current))
                current = [word]
            else:
                current.append(word)
        if current:
            pieces.append(" ".join(current))
        return pieces

    def _windows(self, units: list[_Unit]) -> list[list[_Unit]]:
        """Greedy token windows; each new window re-includes ~overlap tokens of the last."""
        windows: list[list[_Unit]] = []
        start = 0
        while start < len(units):
            end, tokens = start, 0
            while end < len(units) and (
                end == start or tokens + units[end].tokens <= self._config.chunk_size
            ):
                tokens += units[end].tokens
                end += 1
            windows.append(units[start:end])
            if end >= len(units):
                break
            back, overlap = end, 0
            while back - 1 > start and overlap + units[back - 1].tokens <= self._overlap_tokens:
                back -= 1
                overlap += units[back].tokens
            # Sentences longer than the overlap budget would otherwise give no overlap
            # at all; carry the last sentence anyway when it is reasonably short.
            if (
                back == end
                and self._overlap_tokens > 0
                and end - 1 > start
                and units[end - 1].tokens <= self._config.chunk_size // 2
            ):
                back = end - 1
            start = back
        return windows

    def _window_chunks(
        self, parent: ChunkDraft, heading_path: list[str], units: list[_Unit]
    ) -> list[ChunkDraft]:
        chunks: list[ChunkDraft] = []
        for window in self._windows(units):
            parts: list[str] = []
            for i, unit in enumerate(window):
                if i and unit.block_index != window[i - 1].block_index:
                    parts.append("\n\n")
                elif i:
                    parts.append(" ")
                parts.append(unit.text)
            content = "".join(parts)
            pages = [u.page for u in window if u.page is not None]
            chunks.append(
                ChunkDraft(
                    level=ChunkLevel.CHILD,
                    chunk_type=ChunkType.TEXT,
                    content=content,
                    heading_path=heading_path,
                    token_count=self._tokenizer.count(content),
                    page_start=min(pages) if pages else None,
                    page_end=max(pages) if pages else None,
                    bboxes=_bboxes(u.bbox for u in window),
                    parent_id=parent.id,
                )
            )
        return chunks
