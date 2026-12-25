"""Password hashing (Argon2id), JWT access tokens and opaque one-time tokens."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings
from app.core.errors import AuthenticationError

ACCESS_TOKEN_TYPE = "access"  # noqa: S105 - a claim value, not a secret

_password_hasher = PasswordHasher()  # Argon2id with OWASP-aligned library defaults


def hash_password(password: str) -> str:
    """Hash a password with Argon2id. CPU-bound: call from a worker thread."""
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Return True if ``password`` matches ``password_hash``. Never raises."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """True when the hash was made with weaker parameters than the current ones."""
    return _password_hasher.check_needs_rehash(password_hash)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return hash_password(secrets.token_urlsafe(16))


def burn_password_check(password: str) -> None:
    """Spend the same time as a real verification when the user does not exist.

    Keeps login latency flat, so response timing does not reveal which emails
    have accounts.
    """
    verify_password(_dummy_hash(), password)


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    """Validated claims from an access token."""

    subject: uuid.UUID
    jti: str
    issued_at: datetime
    expires_at: datetime


def create_access_token(
    subject: uuid.UUID, settings: Settings, *, now: datetime | None = None
) -> tuple[str, datetime]:
    """Sign a short-lived access token for ``subject``. Returns ``(token, expires_at)``."""
    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_ttl_minutes)
    payload = {
        "sub": str(subject),
        "type": ACCESS_TOKEN_TYPE,
        "jti": uuid.uuid4().hex,
        "iat": issued_at,
        "exp": expires_at,
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    token = jwt.encode(
        payload, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )
    return token, expires_at


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify signature, expiry, issuer, audience and token type.

    Raises:
        AuthenticationError: if the token is invalid for any reason.
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key.get_secret_value(),
            algorithms=[settings.jwt_algorithm],
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": ["sub", "exp", "iat", "jti", "type"]},
        )
        if payload["type"] != ACCESS_TOKEN_TYPE:
            raise AuthenticationError("Invalid access token.")
        return AccessTokenClaims(
            subject=uuid.UUID(payload["sub"]),
            jti=str(payload["jti"]),
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
        )
    except (jwt.PyJWTError, ValueError, TypeError) as exc:
        raise AuthenticationError("Invalid or expired access token.") from exc


def generate_opaque_token() -> str:
    """A URL-safe random token (384 bits) for refresh / reset / CSRF use."""
    return secrets.token_urlsafe(48)


def hash_token(token: str) -> str:
    """SHA-256 hex digest. Opaque tokens are stored only as hashes.

    A fast hash is fine here: the tokens are high-entropy random values, so
    brute-forcing the digest is infeasible.
    """
    return hashlib.sha256(token.encode()).hexdigest()
