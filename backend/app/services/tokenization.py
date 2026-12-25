"""Token counting that matches the embedding model's tokenizer."""

from __future__ import annotations

import logging
import math
import re
from functools import lru_cache
from typing import Protocol

logger = logging.getLogger(__name__)

_WORD_OR_SYMBOL = re.compile(r"\w+|[^\w\s]", re.UNICODE)


class Tokenizer(Protocol):
    """Counts tokens the way the embedding model will."""

    def count(self, text: str) -> int:
        """Number of tokens in ``text`` (no special tokens)."""


class HuggingFaceTokenizer:
    """Exact counts using the model's own ``tokenizer.json`` (fast Rust tokenizer)."""

    def __init__(self, model_name: str) -> None:
        from tokenizers import Tokenizer as RustTokenizer

        self._tokenizer = RustTokenizer.from_pretrained(model_name)

    def count(self, text: str) -> int:
        """Exact token count."""
        return len(self._tokenizer.encode(text, add_special_tokens=False).ids)


class ApproximateTokenizer:
    """Offline fallback calibrated for XLM-R style subword vocabularies.

    Latin words average ~4 characters per token; Indic scripts split finer, ~3.
    """

    def count(self, text: str) -> int:
        """Estimated token count (never zero for non-empty text)."""
        total = 0
        for piece in _WORD_OR_SYMBOL.findall(text):
            divisor = 4 if piece.isascii() else 3
            total += max(1, math.ceil(len(piece) / divisor))
        return total


@lru_cache(maxsize=4)
def get_tokenizer(model_name: str) -> Tokenizer:
    """The model's tokenizer, or the approximation if it cannot be loaded (offline)."""
    try:
        return HuggingFaceTokenizer(model_name)
    except Exception:
        logger.warning(
            "could not load tokenizer; using approximate token counts",
            extra={"model": model_name},
            exc_info=True,
        )
        return ApproximateTokenizer()
