"""CSV files (spreadsheet exports) as tables.

The rows are split into batches, and each batch becomes its own table block that
repeats the header row. A batch then becomes one searchable chunk that still makes
sense on its own ("Product | Price | Quantity" above every slice of rows), and its
caption says which spreadsheet rows it holds so an answer can point back to them.
"""

from __future__ import annotations

import csv
import io

from app.services.csv_dialect import guess_delimiter
from app.services.ingestion.document_model import Block, BlockKind, ParsedDocument

# A batch stays well under one child chunk (500 tokens; digits tokenise densely).
MAX_BATCH_CHARS = 1200
MAX_BATCH_ROWS = 40
MAX_CELL_CHARS = 300


def decode_csv(data: bytes) -> str:
    """UTF-8 (with or without BOM), else the Windows code page older Excel uses."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _read_rows(text: str) -> list[tuple[int, list[str]]]:
    """Non-empty rows with their spreadsheet row number (blank rows still count)."""
    reader = csv.reader(io.StringIO(text), delimiter=guess_delimiter(text))
    rows = []
    for number, row in enumerate(reader, start=1):
        cells = [" ".join(cell.split())[:MAX_CELL_CHARS] for cell in row]
        if any(cells):
            rows.append((number, cells))
    return rows


def _header(first: list[str], width: int) -> list[str]:
    names = [cell or f"Column {i}" for i, cell in enumerate(first, start=1)]
    return names + [f"Column {i}" for i in range(len(names) + 1, width + 1)]


def read_table(data: bytes) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(header, data rows with their spreadsheet row number), every row padded to the width."""
    rows = _read_rows(decode_csv(data))
    if not rows:
        return [], []
    width = max(len(row) for _, row in rows)
    header = _header(rows[0][1], width)
    return header, [(number, row + [""] * (width - len(row))) for number, row in rows[1:]]


def parse_csv(data: bytes) -> ParsedDocument:
    """A short description of the table, then the rows in header-repeating batches."""
    header, body = read_table(data)
    if not header:
        return ParsedDocument(blocks=[])
    width = len(header)

    blocks = [
        Block(
            kind=BlockKind.PARAGRAPH,
            text=(
                f"A table with {len(body):,} data rows and {width} columns: {', '.join(header)}."
            ),
        )
    ]
    batch: list[list[str]] = []
    numbers: list[int] = []
    size = 0

    def flush() -> None:
        nonlocal batch, numbers, size
        if not batch:
            return
        first, last = numbers[0], numbers[-1]
        caption = f"Rows {first}-{last}" if last > first else f"Row {first}"
        blocks.append(
            Block(kind=BlockKind.TABLE, text=caption, rows=[header, *batch], caption=caption)
        )
        batch, numbers, size = [], [], 0

    for number, row in body:
        row_size = sum(len(cell) + 3 for cell in row)
        if batch and (size + row_size > MAX_BATCH_CHARS or len(batch) >= MAX_BATCH_ROWS):
            flush()
        batch.append(row)
        numbers.append(number)
        size += row_size
    flush()
    return ParsedDocument(blocks=blocks)
