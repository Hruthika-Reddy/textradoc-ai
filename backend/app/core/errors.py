"""Domain errors and the single JSON error envelope every endpoint returns.

Shape::

    {"error": {"code": "not_found", "message": "...", "details": null, "request_id": "..."}}
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Any, ClassVar

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_ctx


class AppError(Exception):
    """Base class for errors that map cleanly onto an HTTP response."""

    status_code: ClassVar[int] = HTTPStatus.INTERNAL_SERVER_ERROR
    code: ClassVar[str] = "internal_error"
    default_message: ClassVar[str] = "An unexpected error occurred."

    def __init__(self, message: str | None = None, *, details: Any = None) -> None:
        self.message = message or self.default_message
        self.details = details
        super().__init__(self.message)

    @property
    def headers(self) -> dict[str, str] | None:
        """Extra response headers (e.g. ``Retry-After``)."""
        return None


class BadRequestError(AppError):
    """The request is well-formed but cannot be processed as asked."""

    status_code = HTTPStatus.BAD_REQUEST
    code = "bad_request"
    default_message = "The request could not be processed."


class InvalidTokenError(BadRequestError):
    """A one-time token (password reset, invite) is unknown, used or expired."""

    code = "invalid_token"
    default_message = "This link is invalid or has expired."


class AuthenticationError(AppError):
    """Missing or invalid credentials."""

    status_code = HTTPStatus.UNAUTHORIZED
    code = "not_authenticated"
    default_message = "Authentication required."


class InvalidCredentialsError(AuthenticationError):
    """Wrong email/password. One message for both, so accounts cannot be enumerated."""

    code = "invalid_credentials"
    default_message = "Incorrect email or password."


class PermissionDeniedError(AppError):
    """Authenticated, but not allowed to do this."""

    status_code = HTTPStatus.FORBIDDEN
    code = "permission_denied"
    default_message = "You do not have permission to perform this action."


class CsrfError(PermissionDeniedError):
    """Cookie-authenticated, state-changing request without a matching CSRF token."""

    code = "csrf_failed"
    default_message = "CSRF token missing or invalid."


class NotFoundError(AppError):
    """The resource does not exist (or the caller may not know it exists)."""

    status_code = HTTPStatus.NOT_FOUND
    code = "not_found"
    default_message = "Resource not found."


class ConflictError(AppError):
    """The request conflicts with current state, e.g. a duplicate."""

    status_code = HTTPStatus.CONFLICT
    code = "conflict"
    default_message = "The resource already exists."


class PayloadTooLargeError(AppError):
    """An upload exceeds the configured size limit."""

    status_code = HTTPStatus.REQUEST_ENTITY_TOO_LARGE
    code = "payload_too_large"
    default_message = "The upload is too large."


class ServiceUnavailableError(AppError):
    """A dependency (e.g. every LLM provider) is down or not configured."""

    status_code = HTTPStatus.SERVICE_UNAVAILABLE
    code = "service_unavailable"
    default_message = "The service is temporarily unavailable. Please try again."


class RateLimitedError(AppError):
    """Too many requests of one kind in the current window."""

    status_code = HTTPStatus.TOO_MANY_REQUESTS
    code = "rate_limited"
    default_message = "Too many requests. Please slow down."

    def __init__(self, message: str | None = None, *, retry_after: int) -> None:
        super().__init__(message, details={"retry_after": retry_after})
        self.retry_after = retry_after

    @property
    def headers(self) -> dict[str, str] | None:
        """Tell clients when to try again."""
        return {"Retry-After": str(self.retry_after)}


class UnsupportedMediaTypeError(AppError):
    """The file type is not supported, or its content does not match its extension."""

    status_code = HTTPStatus.UNSUPPORTED_MEDIA_TYPE
    code = "unsupported_media_type"
    default_message = "This file type is not supported."


_HTTP_STATUS_CODES: dict[int, str] = {
    400: "bad_request",
    401: "not_authenticated",
    403: "permission_denied",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    415: "unsupported_media_type",
    429: "rate_limited",
}


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    """Build the error envelope, stamped with the current request id."""
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": request_id_ctx.get(),
        }
    }


def _auth_headers(status_code: int) -> dict[str, str] | None:
    return {"WWW-Authenticate": "Bearer"} if status_code == HTTPStatus.UNAUTHORIZED else None


async def _handle_app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - narrowed by registration
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(exc.code, exc.message, exc.details),
        headers=(_auth_headers(exc.status_code) or {}) | (exc.headers or {}) or None,
    )


async def _handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    # Keep only JSON-safe fields; ``ctx`` may hold exception objects.
    details = [
        {"loc": list(err.get("loc", ())), "msg": err.get("msg"), "type": err.get("type")}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=HTTPStatus.UNPROCESSABLE_ENTITY,
        content=error_body("validation_error", "Request validation failed.", details),
    )


async def _handle_http_exception(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    code = _HTTP_STATUS_CODES.get(exc.status_code, "http_error")
    headers = dict(exc.headers or {}) | (_auth_headers(exc.status_code) or {})
    return JSONResponse(
        status_code=exc.status_code,
        content=error_body(code, str(exc.detail)),
        headers=headers or None,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Install handlers so every error leaves the API in the same envelope.

    Unhandled exceptions are converted in ``RequestContextMiddleware`` so they are
    logged with the request id before the response is built.
    """
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
