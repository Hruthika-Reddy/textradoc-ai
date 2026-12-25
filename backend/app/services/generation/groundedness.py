"""Post-generation faithfulness check (LLM as judge)."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from app.services.generation.citations import split_sentences
from app.services.generation.prompts import NOT_FOUND_MESSAGE, judge_messages
from app.services.generation.usage import UsageMeter
from app.services.llm_providers.base import (
    GenerationOptions,
    LLMError,
    LLMProvider,
    parse_json_object,
)
from app.services.retrieval.service import Source

logger = logging.getLogger(__name__)

MAX_SENTENCES = 30

_CITATION = re.compile(r"\[\d+\]")
_NOT_FOUND = " ".join(NOT_FOUND_MESSAGE.casefold().split())
# "I couldn't find the hotel limit in your documents." and similar partial admissions.
_NOT_FOUND_EN = re.compile(r"^i (couldn't|could not|can't|cannot) find\b.*\bdocuments?\b")


def is_claim(sentence: str) -> bool:
    """False for "this isn't in your documents" sentences: they state an absence, not a
    fact taken from the sources, so judging them only lowers the score wrongly."""
    text = " ".join(_CITATION.sub("", sentence).casefold().split())
    return text != _NOT_FOUND and not _NOT_FOUND_EN.match(text)


@dataclass(slots=True)
class GroundednessReport:
    """Share of checked sentences supported by the sources (None = not checked)."""

    score: float | None
    unsupported: list[str] = field(default_factory=list)
    checked: int = 0


class GroundednessChecker:
    """Asks the judge model, sentence by sentence, whether the answer is supported."""

    def __init__(self, llm: LLMProvider, meter: UsageMeter) -> None:
        self._llm = llm
        self._meter = meter

    async def check(self, answer: str, sources: Sequence[Source]) -> GroundednessReport:
        """Judge the answer. Never raises: a failed check reports ``score=None``."""
        sentences = [s for s in split_sentences(answer) if is_claim(s)][:MAX_SENTENCES]
        if not sentences or not sources:
            return GroundednessReport(score=None)
        options = GenerationOptions(temperature=0.0, max_output_tokens=800, json_mode=True)
        try:
            completion = await self._llm.complete(judge_messages(sentences, sources), options)
            self._meter.add(completion.usage)
            verdicts = parse_json_object(completion.text).get("verdicts")
        except (LLMError, ValueError):
            logger.warning("groundedness check failed", exc_info=True)
            return GroundednessReport(score=None)
        if not isinstance(verdicts, list):
            return GroundednessReport(score=None)

        supported: dict[int, bool] = {}
        for verdict in verdicts:
            if not isinstance(verdict, dict):
                continue
            number, ok = verdict.get("sentence"), verdict.get("supported")
            if isinstance(number, int) and 1 <= number <= len(sentences) and isinstance(ok, bool):
                supported[number] = ok
        if not supported:
            return GroundednessReport(score=None)
        unsupported = [sentences[n - 1] for n, ok in sorted(supported.items()) if not ok]
        score = round(sum(supported.values()) / len(supported), 3)
        return GroundednessReport(score=score, unsupported=unsupported, checked=len(supported))
