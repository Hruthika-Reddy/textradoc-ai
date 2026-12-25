"""Voice transcription response."""

from __future__ import annotations

from pydantic import BaseModel


class TranscriptRead(BaseModel):
    """What was said, and in which language."""

    text: str
    language: str
    language_probability: float
    duration_seconds: float
