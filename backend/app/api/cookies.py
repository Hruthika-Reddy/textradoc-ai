"""Auth cookies.

* access token  - httpOnly, path ``/``, short-lived
* refresh token - httpOnly, path ``/api/v1/auth`` only, long-lived
* CSRF token    - readable by JS; echoed back in ``X-CSRF-Token`` (double-submit)
"""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Response

from app.core.config import Settings
from app.core.security import generate_opaque_token
from app.services.auth import IssuedTokens

ACCESS_COOKIE = "documind_access"
REFRESH_COOKIE = "documind_refresh"
CSRF_COOKIE = "documind_csrf"
CSRF_HEADER = "X-CSRF-Token"


def _seconds_until(moment: datetime) -> int:
    return max(0, int((moment - datetime.now(UTC)).total_seconds()))


def _set(
    response: Response,
    settings: Settings,
    key: str,
    value: str,
    *,
    max_age: int,
    path: str,
    httponly: bool,
) -> None:
    response.set_cookie(
        key,
        value,
        max_age=max_age,
        path=path,
        domain=settings.cookie_domain,
        secure=settings.cookie_secure,
        httponly=httponly,
        samesite=settings.cookie_samesite,
    )


def set_auth_cookies(response: Response, tokens: IssuedTokens, settings: Settings) -> None:
    """Attach the session cookies (and a fresh CSRF token) to ``response``."""
    refresh_max_age = _seconds_until(tokens.refresh_expires_at)
    _set(
        response,
        settings,
        ACCESS_COOKIE,
        tokens.access_token,
        max_age=_seconds_until(tokens.access_expires_at),
        path="/",
        httponly=True,
    )
    _set(
        response,
        settings,
        REFRESH_COOKIE,
        tokens.refresh_token,
        max_age=refresh_max_age,
        path=settings.refresh_cookie_path,
        httponly=True,
    )
    _set(
        response,
        settings,
        CSRF_COOKIE,
        generate_opaque_token(),
        max_age=refresh_max_age,
        path="/",
        httponly=False,
    )


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    """Expire every session cookie."""
    for key, path in (
        (ACCESS_COOKIE, "/"),
        (REFRESH_COOKIE, settings.refresh_cookie_path),
        (CSRF_COOKIE, "/"),
    ):
        response.delete_cookie(
            key,
            path=path,
            domain=settings.cookie_domain,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,
        )
