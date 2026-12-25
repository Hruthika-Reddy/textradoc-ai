"""Parsers produce structured blocks. Office/PDF tests run where the libraries exist."""

from __future__ import annotations

import io

import pytest

from app.db.models import FileType
from app.services.ingestion.document_model import BlockKind
from app.services.ingestion.errors import IngestionError
from app.services.ingestion.parsers import parse_document

MARKDOWN = """# Handbook

Intro paragraph.

## Leave policy

Employees get 20 days.

Table 1: Leave types

| Type | Days |
|------|------|
| Annual | 20 |
| Sick | 10 |

```
code block stays
```
"""


def test_markdown_structure() -> None:
    parsed = parse_document(FileType.MARKDOWN, MARKDOWN.encode())
    kinds = [(b.kind, b.level) for b in parsed.blocks]
    assert (BlockKind.HEADING, 1) in kinds
    assert (BlockKind.HEADING, 2) in kinds
    table = next(b for b in parsed.blocks if b.kind is BlockKind.TABLE)
    assert table.rows == [["Type", "Days"], ["Annual", "20"], ["Sick", "10"]]
    assert table.caption == "Table 1: Leave types"
    assert any("code block stays" in b.text for b in parsed.blocks)


def test_plain_text_paragraphs_and_bom() -> None:
    parsed = parse_document(FileType.TXT, "\ufeffFirst paragraph.\n\nSecond one.".encode())
    assert [b.text for b in parsed.blocks] == ["First paragraph.", "Second one."]


def test_docx_headings_and_tables() -> None:
    docx = pytest.importorskip("docx", exc_type=ImportError)
    document = docx.Document()
    document.add_heading("Policy", level=1)
    document.add_paragraph("Body text.")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "A", "B"
    table.cell(1, 0).text, table.cell(1, 1).text = "1", "2"
    buffer = io.BytesIO()
    document.save(buffer)

    parsed = parse_document(FileType.DOCX, buffer.getvalue())
    assert parsed.blocks[0].kind is BlockKind.HEADING
    assert parsed.blocks[0].text == "Policy"
    assert any(
        b.kind is BlockKind.TABLE and b.rows == [["A", "B"], ["1", "2"]] for b in parsed.blocks
    )


def test_pptx_one_page_per_slide() -> None:
    pptx = pytest.importorskip("pptx", exc_type=ImportError)
    from pptx.util import Inches

    deck = pptx.Presentation()
    for title in ("Intro", "Results"):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = f"{title} body"
    extra = deck.slides.add_slide(deck.slide_layouts[6])
    extra.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = "Loose"
    buffer = io.BytesIO()
    deck.save(buffer)

    parsed = parse_document(FileType.PPTX, buffer.getvalue())
    assert len(parsed.pages) == 3
    headings = [b.text for b in parsed.blocks if b.kind is BlockKind.HEADING]
    assert headings[:2] == ["Intro", "Results"]
    assert {b.page for b in parsed.blocks} == {1, 2, 3}


def _make_pdf() -> bytes:
    fitz = pytest.importorskip("fitz", exc_type=ImportError)
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text((72, 80), "Quarterly Results", fontsize=20)
    page.insert_text((72, 120), "Revenue grew by twelve percent this quarter.", fontsize=11)
    page.insert_text((72, 140), "Costs were flat compared with last year.", fontsize=11)
    data: bytes = pdf.tobytes()
    return data


def test_pdf_headings_and_bboxes() -> None:
    parsed = parse_document(FileType.PDF, _make_pdf())
    heading = next(b for b in parsed.blocks if b.kind is BlockKind.HEADING)
    assert heading.text == "Quarterly Results"
    body = [b for b in parsed.blocks if b.kind is BlockKind.PARAGRAPH]
    assert body and body[0].page == 1 and body[0].bbox is not None
    assert parsed.pages[0].has_text_layer
    assert parsed.ocr_pages == []


def test_corrupt_pdf_is_a_permanent_error() -> None:
    pytest.importorskip("fitz", exc_type=ImportError)
    with pytest.raises(IngestionError):
        parse_document(FileType.PDF, b"%PDF-1.7 garbage")


def test_html_keeps_the_article_and_drops_navigation() -> None:
    pytest.importorskip("trafilatura", exc_type=ImportError)
    page = b"""<html><head><title>Leave policy</title></head><body>
    <nav><a href="/">Home</a> | <a href="/jobs">Jobs</a></nav>
    <article>
      <h1>Leave policy</h1>
      <p>Employees receive twenty days of paid leave per year, plus public holidays.
      Requests longer than three days need two weeks of notice.</p>
      <h2>Sick leave</h2>
      <p>Up to ten days of paid sick leave are available each year. A doctor's note is
      required for absences longer than three consecutive working days.</p>
    </article>
    <footer>Copyright 2026. Cookie settings.</footer>
    </body></html>"""
    parsed = parse_document(FileType.URL, page)
    assert parsed.title == "Leave policy"
    assert "twenty days of paid leave" in parsed.text
    assert "doctor's note" in parsed.text
    assert "Cookie settings" not in parsed.text
    assert any(b.kind is BlockKind.HEADING for b in parsed.blocks)


def test_script_only_page_fails_clearly() -> None:
    pytest.importorskip("trafilatura", exc_type=ImportError)
    with pytest.raises(IngestionError, match="No readable article text"):
        parse_document(
            FileType.URL, b'<html><body><div id="root"></div><script>x()</script></body></html>'
        )


SALES = (
    "Order ID,Date,Product,Price,Quantity,Purchase Type\n"
    + "".join(
        f"{1000 + i},2026-03-{1 + i % 28:02d},Widget {i},{10 + i}.50,{i % 5 + 1},Online\n"
        for i in range(120)
    )
).encode()


def test_csv_becomes_header_repeating_row_batches() -> None:
    from app.services.ingestion.parsers.csv_table import MAX_BATCH_CHARS

    doc = parse_document(FileType.CSV, SALES)
    summary, *tables = doc.blocks
    assert summary.kind is BlockKind.PARAGRAPH
    assert "120 data rows and 6 columns" in summary.text and "Purchase Type" in summary.text

    assert len(tables) > 1 and all(t.kind is BlockKind.TABLE for t in tables)
    for table in tables:
        assert table.rows is not None
        assert table.rows[0] == [
            "Order ID",
            "Date",
            "Product",
            "Price",
            "Quantity",
            "Purchase Type",
        ]
        assert sum(len(c) + 3 for row in table.rows[1:] for c in row) <= MAX_BATCH_CHARS
    # Captions use spreadsheet row numbers (row 1 is the header) and cover every row once.
    assert tables[0].caption is not None and tables[0].caption.startswith("Rows 2-")
    data_rows = [row for t in tables for row in (t.rows or [])[1:]]
    assert [row[0] for row in data_rows] == [str(1000 + i) for i in range(120)]
    assert tables[-1].caption is not None and tables[-1].caption.endswith("-121")


def test_csv_from_excel_with_semicolons_and_windows_encoding() -> None:
    data = "Produkt;Preis;\r\nCafé crème;3,50;extra\r\n\r\n;;\r\nThé;2,90\r\n".encode("cp1252")
    summary, table = parse_document(FileType.CSV, data).blocks
    assert table.rows == [
        ["Produkt", "Preis", "Column 3"],
        ["Café crème", "3,50", "extra"],
        ["Thé", "2,90", ""],
    ]
    assert "2 data rows" in summary.text
    assert parse_document(FileType.CSV, b"\n,,\n").blocks == []


def test_csv_captions_keep_spreadsheet_row_numbers_across_blank_rows() -> None:
    data = b"Name,Score\n\nAsha,9\n,\nRavi,7\n"
    _, table = parse_document(FileType.CSV, data).blocks
    assert table.caption == "Rows 3-5"  # Asha is on row 3, Ravi on row 5


@pytest.mark.parametrize(
    ("text", "delimiter"),
    [
        ("a,b,c\n1,2,3\n", ","),
        ("Produkt;Preis\nCafé;3,50\nThé;2,90\n", ";"),  # decimal commas
        ("a\tb\n1,5\t2\n", "\t"),
        ("a|b\n1|2\n", "|"),
        ("just one column\nof questions?\n", ","),
    ],
)
def test_guess_delimiter(text: str, delimiter: str) -> None:
    from app.services.csv_dialect import guess_delimiter

    assert guess_delimiter(text) == delimiter
