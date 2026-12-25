"""Authentication request/response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, EmailStr, StringConstraints

from app.schemas.user import UserRead


def _lowercase(value: str) -> str:
    return value.strip().lower()


def _check_password_strength(value: str) -> str:
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("password must contain at least one letter and one digit")
    return value


Email = Annotated[EmailStr, AfterValidator(_lowercase)]
NewPassword = Annotated[
    str, StringConstraints(min_length=8, max_length=128), AfterValidator(_check_password_strength)
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegisterRequest(BaseModel):
    """Create an account."""

    email: Email
    password: NewPassword
    full_name: FullName


class LoginRequest(BaseModel):
    """Exchange credentials for a session."""

    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class TokenResponse(BaseModel):
    """Returned on login/refresh.

    The browser relies on the httpOnly cookies; ``access_token`` is also returned
    for non-browser clients (CLI, Swagger UI) that send ``Authorization: Bearer``.
    """

    access_token: str
    token_type: Literal["bearer"] = "bearer"  # noqa: S105 - OAuth2 token type, not a secret
    expires_at: datetime
    user: UserRead


class PasswordResetRequest(BaseModel):
    """Ask for a reset link. Always answered with 202, whether or not the email exists."""

    email: Email


class PasswordResetConfirm(BaseModel):
    """Set a new password using the token from the reset link."""

    token: Annotated[str, StringConstraints(min_length=16, max_length=256)]
    new_password: NewPassword
