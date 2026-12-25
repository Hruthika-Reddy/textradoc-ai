"""Chat threads as Markdown (PDF is printed from the browser, which renders every script)."""

from __future__ import annotations

import unicodedata
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.db.models import Message, MessageRole


def export_filename(title: str, extension: str = "md") -> str:
    """A safe download name from the thread title (letters, digits, marks, - and _).

    Combining marks are kept so Indic words (whose vowel signs are marks) stay intact.
    """
    kept = "".join(ch for ch in title if ch in "-_ " or unicodedata.category(ch)[0] in "LNM")
    stem = "-".join(kept.split())[:60].strip("-") or "chat"
    return f"{stem}.{extension}"


def _source_line(citation: dict[str, Any]) -> str:
    page = citation.get("page")
    page_end = citation.get("page_end")
    where = ""
    if page is not None:
        where = f", p. {page}" if not page_end or page_end == page else f", pp. {page}-{page_end}"
    section = " > ".join(citation.get("heading_path") or [])
    section_text = f" — {section}" if section else ""
    title = citation.get("document_title", "Document")
    return f"[{citation.get('index')}] {title}{where}{section_text}"


def thread_markdown(title: str, messages: Sequence[Message], *, exported_at: datetime) -> str:
    """The whole conversation: questions, answers with citations, then their sources."""
    lines = [
        f"# {title}",
        "",
        f"_Exported from TextraDoc AI on {exported_at:%Y-%m-%d %H:%M} UTC._",
        "",
    ]
    for message in messages:
        if message.role is MessageRole.USER:
            lines += ["## Question", "", message.content.strip(), ""]
            continue
        lines += ["### Answer", "", message.content.strip(), ""]
        meta = message.meta or {}
        if message.groundedness_score is not None:
            lines += [f"_Groundedness: {round(message.groundedness_score * 100)}%_", ""]
        if meta.get("not_found"):
            continue
        if message.citations:
            lines += ["**Sources**", ""]
            lines += [f"- {_source_line(c)}" for c in message.citations]
            lines.append("")
    lines += ["---", "", "_AI-generated answers can be wrong. Check the cited sources._", ""]
    return "\n".join(lines)
