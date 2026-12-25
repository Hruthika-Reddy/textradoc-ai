"""Registration, login, refresh-token rotation, logout and password reset."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

import anyio
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    AuthenticationError,
    ConflictError,
    InvalidCredentialsError,
    InvalidTokenError,
)
from app.core.security import (
    burn_password_check,
    create_access_token,
    generate_opaque_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    verify_password,
)
from app.db.base import utcnow
from app.db.models import PasswordResetToken, RefreshToken, User
from app.repositories.tokens import PasswordResetTokenRepository, RefreshTokenRepository
from app.repositories.users import UserRepository
from app.repositories.workspaces import WorkspaceRepository
from app.services.email import EmailSender

logger = logging.getLogger(__name__)

PERSONAL_WORKSPACE_NAME = "Personal workspace"


@dataclass(frozen=True, slots=True)
class ClientInfo:
    """Where a login came from; stored on the refresh token for session auditing."""

    user_agent: str | None
    ip_address: str | None


@dataclass(frozen=True, slots=True)
class IssuedTokens:
    """A fresh access/refresh token pair."""

    access_token: str
    access_expires_at: datetime
    refresh_token: str
    refresh_expires_at: datetime


@dataclass(frozen=True, slots=True)
class AuthResult:
    """The authenticated user and their new tokens."""

    user: User
    tokens: IssuedTokens


class AuthService:
    """Owns the auth transaction boundary: every public method commits or raises."""

    def __init__(
        self, session: AsyncSession, settings: Settings, email_sender: EmailSender
    ) -> None:
        self._session = session
        self._settings = settings
        self._email_sender = email_sender
        self._users = UserRepository(session)
        self._refresh_tokens = RefreshTokenRepository(session)
        self._reset_tokens = PasswordResetTokenRepository(session)
        self._workspaces = WorkspaceRepository(session)

    async def register(self, *, email: str, password: str, full_name: str) -> User:
        """Create a user and their personal workspace.

        Raises:
            ConflictError: if the email is already registered.
        """
        if await self._users.get_by_email(email) is not None:
            raise ConflictError("An account with this email already exists.")

        password_hash = await anyio.to_thread.run_sync(hash_password, password)
        user = User(email=email, password_hash=password_hash, full_name=full_name)
        self._users.add(user)
        try:
            await self._session.flush()
            await self._workspaces.create_with_owner(name=PERSONAL_WORKSPACE_NAME, owner_id=user.id)
            await self._session.commit()
        except IntegrityError as exc:  # lost a race with a concurrent registration
            await self._session.rollback()
            raise ConflictError("An account with this email already exists.") from exc

        logger.info("user registered", extra={"user_id": str(user.id)})
        return user

    async def update_profile(self, user: User, *, full_name: str | None) -> User:
        """Change the display name."""
        if full_name is not None:
            user.full_name = full_name
        await self._session.commit()
        return user

    async def login(self, *, email: str, password: str, client: ClientInfo) -> AuthResult:
        """Verify credentials and start a new session (a new refresh-token family).

        Raises:
            InvalidCredentialsError: for an unknown email, wrong password or inactive
                account, with the same message in every case.
        """
        user = await self._users.get_by_email(email)
        if user is None:
            await anyio.to_thread.run_sync(burn_password_check, password)
            raise InvalidCredentialsError

        valid = await anyio.to_thread.run_sync(verify_password, user.password_hash, password)
        if not valid or not user.is_active:
            raise InvalidCredentialsError

        if password_needs_rehash(user.password_hash):
            user.password_hash = await anyio.to_thread.run_sync(hash_password, password)
        now = utcnow()
        user.last_login_at = now
        tokens = self._issue_tokens(user, family_id=uuid.uuid4(), client=client, now=now)
        await self._session.commit()

        logger.info("user logged in", extra={"user_id": str(user.id)})
        return AuthResult(user=user, tokens=tokens)

    async def refresh(self, raw_refresh_token: str, *, client: ClientInfo) -> AuthResult:
        """Rotate a refresh token: revoke the presented one and issue a new pair.

        A token that was already rotated is being replayed, which means it leaked.
        The whole family is revoked so the attacker's copy dies too.

        Raises:
            AuthenticationError: if the token is unknown, revoked, expired, or the
                user is no longer active.
        """
        record = await self._refresh_tokens.get_by_hash_for_update(hash_token(raw_refresh_token))
        if record is None:
            raise AuthenticationError("Invalid refresh token.")

        now = utcnow()
        if record.revoked_at is not None:
            await self._refresh_tokens.revoke_family(record.family_id, now)
            await self._session.commit()
            logger.warning(
                "refresh token reuse detected; session family revoked",
                extra={"user_id": str(record.user_id), "family_id": str(record.family_id)},
            )
            raise AuthenticationError("Refresh token has been revoked.")
        if record.expires_at <= now:
            raise AuthenticationError("Refresh token has expired.")

        user = await self._users.get(record.user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Account is not active.")

        record.revoked_at = now
        tokens = self._issue_tokens(user, family_id=record.family_id, client=client, now=now)
        await self._session.commit()
        return AuthResult(user=user, tokens=tokens)

    async def logout(self, raw_refresh_token: str | None) -> None:
        """End the session: revoke the refresh token's whole family. Idempotent."""
        if not raw_refresh_token:
            return
        record = await self._refresh_tokens.get_by_hash_for_update(hash_token(raw_refresh_token))
        if record is None:
            return
        await self._refresh_tokens.revoke_family(record.family_id, utcnow())
        await self._session.commit()

    async def get_active_user(self, user_id: uuid.UUID) -> User:
        """Load the user behind an access token.

        Raises:
            AuthenticationError: if the user is gone or deactivated.
        """
        user = await self._users.get(user_id)
        if user is None or not user.is_active:
            raise AuthenticationError("Account is not active.")
        return user

    async def request_password_reset(self, email: str) -> None:
        """Email a single-use reset link. Silent for unknown emails (no enumeration)."""
        user = await self._users.get_by_email(email)
        if user is None or not user.is_active:
            return

        now = utcnow()
        await self._reset_tokens.invalidate_for_user(user.id, now)
        raw_token = generate_opaque_token()
        self._reset_tokens.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(raw_token),
                expires_at=now + timedelta(minutes=self._settings.password_reset_ttl_minutes),
            )
        )
        await self._session.commit()

        reset_url = f"{self._settings.frontend_url}/reset-password?token={raw_token}"
        await self._email_sender.send_password_reset(to=user.email, reset_url=reset_url)

    async def reset_password(self, *, token: str, new_password: str) -> None:
        """Redeem a reset token, set the new password and sign out every session.

        Raises:
            InvalidTokenError: if the token is unknown, used or expired.
        """
        record = await self._reset_tokens.get_by_hash_for_update(hash_token(token))
        now = utcnow()
        if record is None or record.used_at is not None or record.expires_at <= now:
            raise InvalidTokenError

        user = await self._users.get(record.user_id)
        if user is None or not user.is_active:
            raise InvalidTokenError

        user.password_hash = await anyio.to_thread.run_sync(hash_password, new_password)
        record.used_at = now
        await self._refresh_tokens.revoke_all_for_user(user.id, now)
        await self._session.commit()
        logger.info("password reset completed", extra={"user_id": str(user.id)})

    def _issue_tokens(
        self, user: User, *, family_id: uuid.UUID, client: ClientInfo, now: datetime
    ) -> IssuedTokens:
        access_token, access_expires_at = create_access_token(user.id, self._settings, now=now)
        raw_refresh = generate_opaque_token()
        refresh_expires_at = now + timedelta(days=self._settings.refresh_token_ttl_days)
        self._refresh_tokens.add(
            RefreshToken(
                user_id=user.id,
                token_hash=hash_token(raw_refresh),
                family_id=family_id,
                expires_at=refresh_expires_at,
                user_agent=(client.user_agent or "")[:512] or None,
                ip_address=client.ip_address,
            )
        )
        return IssuedTokens(
            access_token=access_token,
            access_expires_at=access_expires_at,
            refresh_token=raw_refresh,
            refresh_expires_at=refresh_expires_at,
        )
