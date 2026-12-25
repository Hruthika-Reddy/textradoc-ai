"""OCR for scanned PDF pages (Tesseract, with English/Hindi/Telugu/Kannada packs)."""

from __future__ import annotations

import io
import logging
from collections import defaultdict
from typing import Protocol

from app.services.ingestion.document_model import BBox, Block, BlockKind, ParsedDocument

logger = logging.getLogger(__name__)

MIN_WORD_CONFIDENCE = 30.0


class OcrEngine(Protocol):
    """Turns a page image into positioned text blocks."""

    def recognize(self, image_png: bytes, *, page: int, scale: float) -> list[Block]:
        """OCR one page. ``scale`` converts image pixels to PDF points."""


class TesseractOcr:
    """pytesseract wrapper. Paragraphs become blocks, with bounding boxes in points."""

    def __init__(self, languages: str) -> None:
        self._languages = languages

    @staticmethod
    def is_available() -> bool:
        """True if the tesseract binary is installed."""
        try:
            import pytesseract

            pytesseract.get_tesseract_version()
        except Exception:
            return False
        return True

    def recognize(self, image_png: bytes, *, page: int, scale: float) -> list[Block]:
        """Run Tesseract and group words into paragraphs."""
        import pytesseract
        from PIL import Image

        data = pytesseract.image_to_data(
            Image.open(io.BytesIO(image_png)),
            lang=self._languages,
            output_type=pytesseract.Output.DICT,
        )
        paragraphs: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, word in enumerate(data["text"]):
            if word.strip() and float(data["conf"][i]) >= MIN_WORD_CONFIDENCE:
                paragraphs[(data["block_num"][i], data["par_num"][i])].append(i)

        blocks: list[Block] = []
        for indices in paragraphs.values():  # dict order = Tesseract reading order
            text = " ".join(data["text"][i].strip() for i in indices)
            x0 = min(data["left"][i] for i in indices) * scale
            y0 = min(data["top"][i] for i in indices) * scale
            x1 = max(data["left"][i] + data["width"][i] for i in indices) * scale
            y1 = max(data["top"][i] + data["height"][i] for i in indices) * scale
            blocks.append(
                Block(BlockKind.PARAGRAPH, text, page=page, bbox=BBox(page, x0, y0, x1, y1))
            )
        return blocks


def ocr_pdf_pages(
    data: bytes, page_numbers: list[int], engine: OcrEngine, *, dpi: int
) -> dict[int, list[Block]]:
    """Render each listed page to an image and OCR it."""
    import fitz

    results: dict[int, list[Block]] = {}
    with fitz.open(stream=data, filetype="pdf") as doc:
        for number in page_numbers:
            pixmap = doc[number - 1].get_pixmap(dpi=dpi)
            results[number] = engine.recognize(pixmap.tobytes("png"), page=number, scale=72.0 / dpi)
    return results


def apply_ocr(parsed: ParsedDocument, results: dict[int, list[Block]]) -> None:
    """Merge OCR output into the parsed document, keeping page order."""
    for page in parsed.pages:
        if page.number in results:
            page.text = "\n".join(block.text for block in results[page.number])
            page.ocr_applied = True
    ocr_blocks = [block for blocks in results.values() for block in blocks]
    # sorted() is stable, so blocks within a page keep their reading order.
    parsed.blocks = sorted(parsed.blocks + ocr_blocks, key=lambda block: block.page or 0)
