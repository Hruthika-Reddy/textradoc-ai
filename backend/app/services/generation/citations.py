"""Mapping inline ``[n]`` markers to the sources they cite."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from app.services.retrieval.service import Source

# [1]  [2, 3]  [1][4]  — but not markdown links like [text](url).
_CITATION = re.compile(r"\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})*)\](?!\()")
_SENTENCE_END = re.compile(r"(?<=[.!?।॥])\s+|\n+")
_LIST_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


@dataclass(frozen=True, slots=True)
class CitationMap:
    """Citations actually used by an answer."""

    citations: list[dict[str, Any]]  # in order of first use
    invalid: list[int]  # numbers the model made up


def cited_numbers(text: str) -> list[int]:
    """Distinct citation numbers in order of first appearance."""
    numbers: list[int] = []
    for match in _CITATION.finditer(text):
        for part in re.split(r"[,;]", match.group(1)):
            number = int(part)
            if number not in numbers:
                numbers.append(number)
    return numbers


def map_citations(answer: str, sources: Sequence[Source]) -> CitationMap:
    """Resolve each ``[n]`` to its source; unknown numbers are reported, not kept."""
    by_index = {source.index: source for source in sources}
    citations: list[dict[str, Any]] = []
    invalid: list[int] = []
    for number in cited_numbers(answer):
        source = by_index.get(number)
        if source is None:
            invalid.append(number)
        else:
            citations.append(source.citation())
    return CitationMap(citations=citations, invalid=invalid)


def split_sentences(answer: str) -> list[str]:
    """Sentences worth fact-checking (headings, table rules and fragments are skipped)."""
    sentences: list[str] = []
    for raw in _SENTENCE_END.split(answer):
        sentence = _LIST_MARKER.sub("", raw).strip()
        plain = _CITATION.sub("", sentence).strip(" |-:#*")
        if len(plain) < 12 or raw.lstrip().startswith("#") or set(plain) <= set("|-: "):
            continue
        sentences.append(sentence)
    return sentences
