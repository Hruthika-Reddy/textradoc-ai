"""Guess a CSV file's separator.

``csv.Sniffer`` is easily fooled by decimal commas ("3,50" in a semicolon file from
Excel in many locales). Instead, try each separator on the first lines and keep the
one that splits them into the most consistent number of columns.
"""

from __future__ import annotations

import csv

_CANDIDATES = (",", ";", "\t", "|")
_SAMPLE_LINES = 50


def guess_delimiter(text: str) -> str:
    """The likeliest separator; ``,`` when nothing splits the lines into columns."""
    lines = [line for line in text.splitlines()[:_SAMPLE_LINES] if line.strip()]
    best, best_score = ",", (0.0, 0)
    for delimiter in _CANDIDATES:
        widths = [len(row) for row in csv.reader(lines, delimiter=delimiter)]
        if not widths:
            continue
        common = max(sorted(set(widths)), key=widths.count)
        if common < 2:
            continue
        score = (widths.count(common) / len(widths), common)
        if score > best_score:
            best, best_score = delimiter, score
    return best
