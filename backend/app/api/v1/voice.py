"""Voice questions: speech to text."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, UploadFile

from app.api.deps import CurrentUser, SettingsDep, TranscriberDep, rate_limit
from app.core.errors import BadRequestError, PayloadTooLargeError, ServiceUnavailableError
from app.schemas.common import error_responses
from app.schemas.speech import TranscriptRead

router = APIRouter(prefix="/voice", tags=["voice"])

_AUDIO_TYPES = ("audio/", "video/webm", "application/octet-stream")


@router.post(
    "/transcribe",
    dependencies=[Depends(rate_limit("voice"))],
    responses=error_responses(400, 401, 403, 413, 422, 503),
    summary="Transcribe a recorded question (webm, ogg, wav, mp3, m4a)",
)
async def transcribe(
    user: CurrentUser,
    settings: SettingsDep,
    transcriber: TranscriberDep,
    audio: Annotated[UploadFile, File(description="The recording")],
) -> TranscriptRead:
    if transcriber is None:
        raise ServiceUnavailableError("Voice input is disabled on this server.")
    content_type = (audio.content_type or "").lower()
    if not content_type.startswith(_AUDIO_TYPES):
        raise BadRequestError("Upload an audio recording.")
    limit = settings.max_audio_mb * 1024 * 1024
    data = await audio.read(limit + 1)
    if len(data) > limit:
        raise PayloadTooLargeError(f"Recordings are limited to {settings.max_audio_mb} MB.")
    if not data:
        raise BadRequestError("The recording is empty.")
    result = await transcriber.transcribe(data)
    return TranscriptRead(
        text=result.text,
        language=result.language,
        language_probability=result.language_probability,
        duration_seconds=result.duration_seconds,
    )
