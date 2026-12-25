"""Citation extraction and mapping."""

from __future__ import annotations

import uuid

from app.db.models import ChunkType, FileType
from app.repositories.chunks import ChunkRow
from app.services.generation.citations import cited_numbers, map_citations, split_sentences
from app.services.retrieval.service import RetrievedChunk, Source


def make_source(index: int, page: int = 3) -> Source:
    row = ChunkRow(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        document_title=f"Doc {index}",
        file_type=FileType.PDF,
        parent_id=None,
        chunk_type=ChunkType.TEXT,
        content="Employees receive twenty days of paid leave.",
        heading_path=["Handbook", "Leave"],
        page_start=page,
        page_end=page,
        bboxes=[{"page": page, "x0": 1, "y0": 2, "x1": 3, "y1": 4}],
    )
    return Source(
        index=index,
        document_id=row.document_id,
        document_title=row.document_title,
        file_type=row.file_type,
        heading_path=row.heading_path,
        context=row.content,
        chunks=[RetrievedChunk(row, 0.9)],
    )


def test_cited_numbers_formats() -> None:
    text = "A [2]. B [1, 3] and C [1][4]; see [docs](http://x) and [5;2]."
    assert cited_numbers(text) == [2, 1, 3, 4, 5]
    assert cited_numbers("no citations here") == []


def test_map_citations_resolves_and_reports_invalid() -> None:
    sources = [make_source(1, page=3), make_source(2, page=7)]
    mapped = map_citations("Leave is 20 days [2]. Also [1] and [9].", sources)
    assert [c["index"] for c in mapped.citations] == [2, 1]
    first = mapped.citations[0]
    assert first["page"] == 7
    assert first["document_title"] == "Doc 2"
    assert first["chunk_id"] == str(sources[1].primary.id)
    assert first["bboxes"] == [{"page": 7, "x0": 1, "y0": 2, "x1": 3, "y1": 4}]
    assert mapped.invalid == [9]


def test_split_sentences_skips_headings_tables_and_fragments() -> None:
    answer = (
        "## Summary\n"
        "Employees receive twenty days of leave [1]. Unused leave carries over [1].\n"
        "| Type | Days |\n|---|---|\n"
        "- Sick leave is ten days per year [2].\n"
        "Ok."
    )
    assert split_sentences(answer) == [
        "Employees receive twenty days of leave [1].",
        "Unused leave carries over [1].",
        "Sick leave is ten days per year [2].",
    ]
