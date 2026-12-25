"""Turns a natural-language question into a keyword query for Postgres full-text search."""

from __future__ import annotations

import re

# Letters and digits of any script, plus the ranges that hold accents and vowel signs
# (Python's \w leaves those out and would cut words apart), minus the Indic dandas.
_WORD = re.compile(
    r"[\w\u0300-\u036F\u0591-\u05C7\u0610-\u061A\u064B-\u065F"
    r"\u0900-\u0963\u0966-\u0DFF\u0E00-\u0EFF\u1000-\u109F\u1780-\u17D3]+",
    re.UNICODE,
)

# Question words and fillers that would otherwise dominate an OR query.
STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "done",
        "have",
        "has",
        "had",
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "this",
        "that",
        "these",
        "those",
        "it",
        "its",
        "i",
        "me",
        "my",
        "we",
        "our",
        "you",
        "your",
        "he",
        "she",
        "they",
        "them",
        "their",
        "there",
        "can",
        "could",
        "should",
        "would",
        "will",
        "shall",
        "may",
        "might",
        "must",
        "about",
        "into",
        "over",
        "under",
        "than",
        "then",
        "so",
        "such",
        "not",
        "no",
        "yes",
        "please",
        "tell",
        "explain",
        "describe",
        "give",
        "show",
        "list",
        "any",
        "all",
        "some",
        "much",
        "many",
        "more",
        "most",
        "also",
        "just",
        "only",
        "very",
        "whats",
        "क्या",
        "है",
        "हैं",
        "था",
        "थे",
        "का",
        "की",
        "के",
        "को",
        "में",
        "से",
        "पर",
        "और",
        "या",
        "यह",
        "वह",
        "कौन",
        "कब",
        "कहाँ",
        "क्यों",
        "कैसे",
        "ఏమిటి",
        "ఏది",
        "ఎవరు",
        "ఎప్పుడు",
        "ఎక్కడ",
        "ఎందుకు",
        "ఎలా",
        "మరియు",
        "లో",
        "ಏನು",
        "ಯಾವುದು",
        "ಯಾರು",
        "ಯಾವಾಗ",
        "ಎಲ್ಲಿ",
        "ಏಕೆ",
        "ಹೇಗೆ",
        "ಮತ್ತು",
    ]
)
MAX_TERMS = 24


def keyword_query(text: str) -> str:
    """Distinct, lower-cased content words joined by spaces ('' if none remain).

    Postgres then turns this into an OR query (see the search repository), so a
    passage matching *some* of the words still ranks.
    """
    terms: list[str] = []
    for match in _WORD.finditer(text.lower()):
        word = match.group(0).strip("_")
        if len(word) < 2 or word in STOPWORDS or word in terms:
            continue
        terms.append(word)
        if len(terms) == MAX_TERMS:
            break
    return " ".join(terms)
