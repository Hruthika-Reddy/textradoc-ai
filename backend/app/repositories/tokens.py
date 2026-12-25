"""Refresh and password-reset token persistence."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import PasswordResetToken, RefreshToken


class RefreshTokenRepository:
    """Refresh tokens, looked up by hash."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_hash_for_update(self, token_hash: str) -> RefreshToken | None:
        """Lock the row so two concurrent refreshes cannot both rotate the same token."""
        result = await self._session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash).with_for_update()
        )
        return result.scalar_one_or_none()

    def add(self, token: RefreshToken) -> None:
        """Stage a new refresh token."""
        self._session.add(token)

    async def revoke_family(self, family_id: uuid.UUID, now: datetime) -> None:
        """Revoke every live token issued from the same login."""
        await self._session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )

    async def revoke_all_for_user(self, user_id: uuid.UUID, now: datetime) -> None:
        """Sign the user out everywhere (e.g. after a password reset)."""
        await self._session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )


class PasswordResetTokenRepository:
    """Single-use password reset tokens."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_hash_for_update(self, token_hash: str) -> PasswordResetToken | None:
        """Lock the row so a token cannot be redeemed twice concurrently."""
        result = await self._session.execute(
            select(PasswordResetToken)
            .where(PasswordResetToken.token_hash == token_hash)
            .with_for_update()
        )
        return result.scalar_one_or_none()

    def add(self, token: PasswordResetToken) -> None:
        """Stage a new reset token."""
        self._session.add(token)

    async def invalidate_for_user(self, user_id: uuid.UUID, now: datetime) -> None:
        """Burn any outstanding tokens so only the newest link works."""
        await self._session.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id == user_id, PasswordResetToken.used_at.is_(None))
            .values(used_at=now)
        )
