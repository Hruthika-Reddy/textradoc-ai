"""Shared fixtures. Unit tests need nothing external."""

from __future__ import annotations

import os

import pytest
from pydantic import SecretStr

# Set before anything imports settings, so no developer .env leaks into tests.
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-that-is-definitely-long-enough")

from app.core.config import Settings

TEST_SECRET = "test-secret-key-that-is-definitely-long-enough"


def make_settings(**overrides: object) -> Settings:
    """Settings for tests; plain-text logs and insecure cookies (http://testserver)."""
    values: dict[str, object] = {
        "environment": "test",
        "jwt_secret_key": SecretStr(TEST_SECRET),
        "cookie_secure": False,
        "log_json": False,
        "log_level": "WARNING",
        # Off by default so tests do not share Redis state; Phase 6 tests turn them on.
        "rate_limit_enabled": False,
        "answer_cache_enabled": False,
        "preload_models": False,
    }
    values.update(overrides)
    return Settings.model_validate(values)


@pytest.fixture
def settings() -> Settings:
    """Default test settings."""
    return make_settings()
