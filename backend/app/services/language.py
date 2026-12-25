"""Best-effort language detection.

The result is only a label: it picks the read-aloud voice, keeps cached answers in
different languages apart and is shown next to a document. It never limits what
language people may use, because the model answers in the language of the question.

Most scripts belong to one main language, so counting letters by script is enough.
Languages written in Latin letters are told apart by their commonest short words.
"""

from __future__ import annotations

import re
from collections import Counter

UNDETERMINED = "und"
_LATIN = "latin"

_SCRIPT_RANGES: tuple[tuple[str, int, int], ...] = (
    (_LATIN, 0x0041, 0x024F),
    (_LATIN, 0x1E00, 0x1EFF),
    ("el", 0x0370, 0x03FF),
    ("ru", 0x0400, 0x052F),
    ("hy", 0x0530, 0x058F),
    ("he", 0x0590, 0x05FF),
    ("ar", 0x0600, 0x06FF),
    ("hi", 0x0900, 0x097F),
    ("bn", 0x0980, 0x09FF),
    ("pa", 0x0A00, 0x0A7F),
    ("gu", 0x0A80, 0x0AFF),
    ("or", 0x0B00, 0x0B7F),
    ("ta", 0x0B80, 0x0BFF),
    ("te", 0x0C00, 0x0C7F),
    ("kn", 0x0C80, 0x0CFF),
    ("ml", 0x0D00, 0x0D7F),
    ("si", 0x0D80, 0x0DFF),
    ("th", 0x0E00, 0x0E7F),
    ("lo", 0x0E80, 0x0EFF),
    ("my", 0x1000, 0x109F),
    ("ka", 0x10A0, 0x10FF),
    ("am", 0x1200, 0x137F),
    ("km", 0x1780, 0x17FF),
    ("ja", 0x3040, 0x30FF),
    ("zh", 0x4E00, 0x9FFF),
    ("ko", 0xAC00, 0xD7AF),
)

_COMMON_WORDS: dict[str, frozenset[str]] = {
    code: frozenset(words.split())
    for code, words in {
        "en": "the and of to is are was what how why which who does do this that with for",
        "fr": (
            "de le la les des du au aux en ils elle combien une est et que qui dans pour pas "
            "sur quel quelle comment sont"
        ),
        "es": "de el la los las una es y que en por para del qué cómo cuál con son está",
        "de": "der die das und ist nicht ein eine mit für von wie was wer sind den dem auf",
        "pt": "de o os as uma é e que em não para do da dos com como qual são está",
        "it": "il lo gli una è e che di per non con del della come sono quale nel",
        "nl": "de het hoeveel een en is van niet wat hoe met voor zijn op dat wie welke",
        "id": "yang dan di ini itu dengan untuk apa adalah dari pada tidak bagaimana",
        "tr": "ve bir bu ne için ile nasıl değil var mı olan nedir çok",  # noqa: RUF001 - Turkish dotless i
        "vi": "và là của có không được cho những các một này trong như",
        "pl": "i w nie na jest się to że z do jak co są dla",
        "sv": "och är det en att som på inte med för vad hur av den",
    }.items()
}
_WORD = re.compile(r"[^\W\d_]+")


def _latin_language(text: str) -> str:
    counts = Counter(_WORD.findall(text.casefold()))
    votes = {code: sum(counts[word] for word in words) for code, words in _COMMON_WORDS.items()}
    best = max(votes, key=lambda code: votes[code])  # ties: the first listed, English
    if votes[best]:
        return best
    return "en" if text.isascii() else UNDETERMINED


def detect_language(text: str, *, sample_chars: int = 20_000) -> str:
    """The likely ISO 639-1 code of ``text``, or ``und`` when it cannot be told."""
    sample = text[:sample_chars]
    counts: Counter[str] = Counter()
    for char in sample:
        if not char.isalpha():
            continue
        code = ord(char)
        for language, low, high in _SCRIPT_RANGES:
            if low <= code <= high:
                counts[language] += 1
                break
    if not counts:
        return UNDETERMINED
    if counts["ja"]:  # Japanese mixes kana with Chinese characters
        counts["ja"] += counts.pop("zh", 0)
    best = counts.most_common(1)[0][0]
    return _latin_language(sample) if best == _LATIN else best
