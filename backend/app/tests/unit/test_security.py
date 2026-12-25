"""Password hashing and token handling."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    verify_password,
)
from app.tests.conftest import make_settings


def test_password_hash_roundtrip() -> None:
    hashed = hash_password("correct horse 1")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "correct horse 1")
    assert not verify_password(hashed, "wrong horse 1")
    assert not password_needs_rehash(hashed)


def test_verify_password_never_raises_on_garbage_hash() -> None:
    assert not verify_password("not-a-hash", "whatever1")


def test_access_token_roundtrip(settings: Settings) -> None:
    user_id = uuid.uuid4()
    token, expires_at = create_access_token(user_id, settings)
    claims = decode_access_token(token, settings)
    assert claims.subject == user_id
    assert claims.expires_at == expires_at.replace(microsecond=0)


def test_expired_access_token_rejected(settings: Settings) -> None:
    past = datetime.now(UTC) - timedelta(hours=1)
    token, _ = create_access_token(uuid.uuid4(), settings, now=past)
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_token_signed_with_other_key_rejected(settings: Settings) -> None:
    other = make_settings(jwt_secret_key="another-secret-key-that-is-long-enough-xx")
    token, _ = create_access_token(uuid.uuid4(), other)
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_token_with_wrong_type_rejected(settings: Settings) -> None:
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "type": "refresh",
            "jti": "x",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
        },
        settings.jwt_secret_key.get_secret_value(),
        algorithm=settings.jwt_algorithm,
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_token_with_wrong_audience_rejected(settings: Settings) -> None:
    other = make_settings(jwt_audience="someone-else")
    token, _ = create_access_token(uuid.uuid4(), other)
    with pytest.raises(AuthenticationError):
        decode_access_token(token, settings)


def test_opaque_tokens_are_unique_and_hashed_deterministically() -> None:
    first, second = generate_opaque_token(), generate_opaque_token()
    assert first != second
    assert len(first) >= 64
    assert hash_token(first) == hash_token(first)
    assert len(hash_token(first)) == 64
