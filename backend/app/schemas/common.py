"""Schemas shared across endpoints."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class ErrorDetail(BaseModel):
    """Body of the error envelope."""

    code: str
    message: str
    details: Any | None = None
    request_id: str | None = None


class ErrorResponse(BaseModel):
    """Every non-2xx response has this shape."""

    error: ErrorDetail


class MessageResponse(BaseModel):
    """A plain acknowledgement."""

    message: str


class LivenessResponse(BaseModel):
    """The process is up."""

    status: Literal["ok"] = "ok"


class ReadinessResponse(BaseModel):
    """Whether every dependency is reachable."""

    status: Literal["ok", "unavailable"]
    checks: dict[str, Literal["ok", "error"]]


def error_responses(*status_codes: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI ``responses=`` entries documenting the error envelope."""
    return {code: {"model": ErrorResponse} for code in status_codes}
