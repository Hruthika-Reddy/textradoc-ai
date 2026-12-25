"""Settings parsing and safety guards."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import normalize_database_url
from app.tests.conftest import make_settings


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+asyncpg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
        (
            "postgresql://u:p@h/db?sslmode=require&channel_binding=require",
            "postgresql+asyncpg://u:p@h/db?ssl=require",
        ),
        ("postgresql+asyncpg://u:p@h/db", "postgresql+asyncpg://u:p@h/db"),
    ],
)
def test_normalize_database_url(raw: str, expected: str) -> None:
    assert normalize_database_url(raw) == expected


def test_cors_origins_accepts_comma_separated() -> None:
    settings = make_settings(cors_origins="http://a.test, http://b.test")
    assert settings.cors_origins == ["http://a.test", "http://b.test"]


def test_short_jwt_secret_rejected() -> None:
    with pytest.raises(ValidationError, match="at least 32"):
        make_settings(jwt_secret_key="too-short")


def test_production_rejects_insecure_cookies() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SECURE"):
        make_settings(environment="production", cookie_secure=False)


def test_production_rejects_placeholder_secret() -> None:
    with pytest.raises(ValidationError, match="placeholder"):
        make_settings(
            environment="production",
            cookie_secure=True,
            jwt_secret_key="change-me-to-a-long-random-string-of-at-least-32-chars",
        )


def test_samesite_none_requires_secure() -> None:
    with pytest.raises(ValidationError, match="COOKIE_SAMESITE"):
        make_settings(cookie_samesite="none", cookie_secure=False)
