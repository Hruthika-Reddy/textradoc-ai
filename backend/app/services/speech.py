"""Speech-to-text for voice questions (faster-whisper, run locally).

The model loads lazily on the first request and is shared by the process. Decoding
runs in a worker thread so the event loop keeps serving other requests.
"""

from __future__ import annotations

import io
import logging
import threading
from dataclasses import dataclass
from typing import Any, Protocol

import anyio

from app.core.errors import BadRequestError, ServiceUnavailableError

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Transcript:
    """Recognised text, its language and the audio length."""

    text: str
    language: str
    language_probability: float
    duration_seconds: float


class Transcriber(Protocol):
    """Turns recorded audio into text."""

    async def transcribe(self, audio: bytes) -> Transcript:
        """Recognise speech in any language the model knows (detected from the audio)."""


class FasterWhisperTranscriber:
    """faster-whisper with a CTranslate2 model (int8 on CPU by default)."""

    def __init__(
        self, model_size: str, *, device: str, compute_type: str, max_seconds: int
    ) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._max_seconds = max_seconds
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel  # type: ignore[import-untyped, unused-ignore]
                except ImportError as exc:  # optional extra not installed
                    raise ServiceUnavailableError(
                        "Voice input is not installed on this server (faster-whisper)."
                    ) from exc
                logger.info("loading whisper model", extra={"model": self._model_size})
                self._model = WhisperModel(
                    self._model_size, device=self._device, compute_type=self._compute_type
                )
            return self._model

    def _run(self, audio: bytes) -> Transcript:
        model = self._load()
        try:
            segments, info = model.transcribe(
                io.BytesIO(audio),
                beam_size=5,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            if info.duration > self._max_seconds:
                raise BadRequestError(f"Recordings are limited to {self._max_seconds} seconds.")
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except (BadRequestError, ServiceUnavailableError):
            raise
        except Exception as exc:  # undecodable or corrupt audio
            logger.info("audio could not be decoded", exc_info=True)
            raise BadRequestError("The recording could not be decoded.") from exc
        return Transcript(
            text=text,
            language=info.language,
            language_probability=round(float(info.language_probability), 3),
            duration_seconds=round(float(info.duration), 2),
        )

    async def transcribe(self, audio: bytes) -> Transcript:
        """Recognise speech off the event loop."""
        return await anyio.to_thread.run_sync(self._run, audio)
