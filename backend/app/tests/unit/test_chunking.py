"""Structure-aware parent/child chunking."""

from __future__ import annotations

import itertools

from app.db.models import ChunkLevel, ChunkType
from app.services.chunking import ChunkingConfig, StructureAwareChunker
from app.services.ingestion.document_model import BBox, Block, BlockKind, ParsedDocument
from app.services.tokenization import ApproximateTokenizer


def make_chunker(
    size: int = 50, overlap: float = 0.2, parent_max: int = 400
) -> StructureAwareChunker:
    return StructureAwareChunker(
        ApproximateTokenizer(),
        ChunkingConfig(chunk_size=size, overlap_ratio=overlap, parent_max_tokens=parent_max),
    )


def sentences(n: int, prefix: str = "Sentence") -> str:
    return " ".join(f"{prefix} number {i} talks about revenue growth." for i in range(n))


def test_heading_paths_and_parent_child_links() -> None:
    doc = ParsedDocument(
        title="Annual Report",
        blocks=[
            Block(BlockKind.HEADING, "Risks", level=1),
            Block(BlockKind.PARAGRAPH, "Market risk is moderate.", page=1),
            Block(BlockKind.HEADING, "Credit risk", level=2),
            Block(BlockKind.PARAGRAPH, "Credit risk is low.", page=2),
            Block(BlockKind.HEADING, "Outlook", level=1),
            Block(BlockKind.PARAGRAPH, "We expect growth.", page=3),
        ],
    )
    drafts = make_chunker().chunk(doc)
    parents = [d for d in drafts if d.level is ChunkLevel.PARENT]
    children = [d for d in drafts if d.level is ChunkLevel.CHILD]

    assert [p.heading_path for p in parents] == [
        ["Annual Report", "Risks"],
        ["Annual Report", "Risks", "Credit risk"],
        ["Annual Report", "Outlook"],
    ]
    parent_ids = {p.id for p in parents}
    assert children and all(c.parent_id in parent_ids for c in children)
    assert children[1].page_start == 2
    assert children[1].embedding_text().startswith("Annual Report > Risks > Credit risk\n\n")


def test_children_respect_size_and_overlap() -> None:
    doc = ParsedDocument(blocks=[Block(BlockKind.PARAGRAPH, sentences(40), page=1)])
    tokenizer = ApproximateTokenizer()
    children = [d for d in make_chunker().chunk(doc) if d.level is ChunkLevel.CHILD]

    assert len(children) > 3
    assert all(c.token_count <= 50 for c in children)
    # Consecutive windows share text (overlap), but are not identical.
    for first, second in itertools.pairwise(children):
        last_sentence = first.content.split(". ")[-1]
        assert last_sentence.rstrip(".") in second.content
        assert first.content != second.content
    assert all(tokenizer.count(c.content) == c.token_count for c in children)


def test_tables_stay_whole_with_caption() -> None:
    rows = [["Region", "Revenue"]] + [[f"R{i}", str(i * 100)] for i in range(60)]
    doc = ParsedDocument(
        blocks=[
            Block(BlockKind.PARAGRAPH, "Intro text.", page=1),
            Block(
                BlockKind.TABLE,
                "",
                page=1,
                bbox=BBox(1, 10, 20, 300, 400),
                rows=rows,
                caption="Table 1: Revenue by region",
            ),
            Block(BlockKind.CAPTION, "Figure 2: Growth chart", page=1),
        ]
    )
    children = [d for d in make_chunker().chunk(doc) if d.level is ChunkLevel.CHILD]
    tables = [c for c in children if c.chunk_type is ChunkType.TABLE]

    assert len(tables) == 1
    assert tables[0].content.startswith("Table 1: Revenue by region")
    assert "| R59 | 5900 |" in tables[0].content  # never split, even when over chunk_size
    assert tables[0].bboxes == [{"page": 1, "x0": 10, "y0": 20, "x1": 300, "y1": 400}]
    assert [c.chunk_type for c in children].count(ChunkType.IMAGE_CAPTION) == 1


def test_large_sections_split_into_several_parents() -> None:
    blocks = [Block(BlockKind.PARAGRAPH, sentences(10, f"P{i}")) for i in range(10)]
    drafts = make_chunker(parent_max=200).chunk(ParsedDocument(blocks=blocks))
    parents = [d for d in drafts if d.level is ChunkLevel.PARENT]
    assert len(parents) > 1
    assert all(p.token_count <= 200 + 120 for p in parents)


def test_oversized_sentence_is_split_by_words() -> None:
    doc = ParsedDocument(blocks=[Block(BlockKind.PARAGRAPH, "word " * 400)])
    children = [d for d in make_chunker().chunk(doc) if d.level is ChunkLevel.CHILD]
    assert len(children) > 1
    assert all(c.token_count <= 50 for c in children)


def test_empty_document_has_no_chunks() -> None:
    assert make_chunker().chunk(ParsedDocument(blocks=[Block(BlockKind.PARAGRAPH, "  ")])) == []


def test_title_heading_is_not_repeated_in_path() -> None:
    doc = ParsedDocument(
        title="Handbook",
        blocks=[
            Block(BlockKind.HEADING, "Handbook", level=1),
            Block(BlockKind.PARAGRAPH, "Intro."),
            Block(BlockKind.HEADING, "Leave", level=2),
            Block(BlockKind.PARAGRAPH, "Twenty days."),
        ],
    )
    paths = [d.heading_path for d in make_chunker().chunk(doc) if d.level is ChunkLevel.PARENT]
    assert paths == [["Handbook"], ["Handbook", "Leave"]]
