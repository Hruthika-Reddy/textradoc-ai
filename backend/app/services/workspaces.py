"""Workspace management: workspaces, members, roles and invitations.

Rules
-----
* Any signed-in user can create workspaces (up to ``max_workspaces_per_user``).
* Owners rename, delete, invite, change roles and remove members.
* A workspace always keeps at least one owner: the last owner cannot be demoted,
  removed or leave.
* Inviting an email that already has an account adds the person at once; otherwise
  an invitation link (token stored as a hash) is emailed. Accepting needs the token
  and an account with the invited email.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import (
    BadRequestError,
    ConflictError,
    InvalidTokenError,
    NotFoundError,
    PermissionDeniedError,
)
from app.core.security import generate_opaque_token, hash_token
from app.db.base import utcnow
from app.db.models import User, Workspace, WorkspaceInvitation, WorkspaceMember, WorkspaceRole
from app.repositories.users import UserRepository
from app.repositories.workspaces import WorkspaceRepository
from app.services.access import WorkspaceAccess
from app.services.email import EmailSender

LAST_OWNER = "A workspace needs at least one owner. Make someone else an owner first."


@dataclass(frozen=True, slots=True)
class Member:
    """A member as listed."""

    user: User
    role: WorkspaceRole
    joined_at: datetime


@dataclass(frozen=True, slots=True)
class InviteOutcome:
    """Either a new member (existing account) or a pending invitation."""

    member: Member | None = None
    invitation: WorkspaceInvitation | None = None
    invite_url: str | None = None  # known only now: the database keeps a hash of the token
    email_sent: bool = False


class WorkspaceService:
    """Workspace and membership operations, with role checks."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        email_sender: EmailSender | None = None,
    ) -> None:
        self._session = session
        self._settings = settings
        self._email = email_sender
        self._workspaces = WorkspaceRepository(session)
        self._users = UserRepository(session)
        self._access = WorkspaceAccess(session)

    # -- workspaces -------------------------------------------------------------------
    async def list_for_user(self, user: User) -> list[tuple[Workspace, WorkspaceRole]]:
        """Every workspace the user can open, with their role in each."""
        return await self._workspaces.list_for_user(user.id)

    async def get(self, workspace_id: uuid.UUID, user: User) -> tuple[Workspace, WorkspaceRole]:
        """One workspace the user belongs to."""
        role = await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        return await self._live(workspace_id), role

    async def create(self, user: User, name: str, description: str | None) -> Workspace:
        """New workspace owned by ``user``.

        Raises:
            BadRequestError: the user already owns the maximum number of workspaces.
        """
        limit = self._require_settings().max_workspaces_per_user
        if await self._workspaces.count_owned(user.id) >= limit:
            raise BadRequestError(f"You can own at most {limit} workspaces.")
        workspace = await self._workspaces.create_with_owner(
            name=name, owner_id=user.id, description=description or None
        )
        await self._session.commit()
        return workspace

    async def update(
        self,
        workspace_id: uuid.UUID,
        user: User,
        *,
        name: str | None,
        description: str | None,
    ) -> tuple[Workspace, WorkspaceRole]:
        """Rename / re-describe (owners only)."""
        role = await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        workspace = await self._live(workspace_id)
        if name is not None:
            workspace.name = name
        if description is not None:
            workspace.description = description or None
        await self._session.commit()
        return workspace, role

    async def delete(self, workspace_id: uuid.UUID, user: User) -> None:
        """Soft-delete (owners only). Your last workspace cannot be deleted."""
        await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        if len(await self._workspaces.list_for_user(user.id)) <= 1:
            raise BadRequestError("You cannot delete your only workspace.")
        workspace = await self._live(workspace_id)
        workspace.deleted_at = utcnow()
        await self._session.commit()

    # -- members ----------------------------------------------------------------------
    async def list_members(self, workspace_id: uuid.UUID, user: User) -> list[Member]:
        """Everyone in the workspace (any member may see the list)."""
        await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        return [Member(u, r, j) for u, r, j in await self._workspaces.list_members(workspace_id)]

    async def change_role(
        self, workspace_id: uuid.UUID, user: User, member_id: uuid.UUID, role: WorkspaceRole
    ) -> Member:
        """Set a member's role (owners only; never your own)."""
        await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        if member_id == user.id:
            raise BadRequestError("You cannot change your own role.")
        membership = await self._membership(workspace_id, member_id)
        if membership.role is WorkspaceRole.OWNER and role is not WorkspaceRole.OWNER:
            await self._ensure_other_owner(workspace_id)
        membership.role = role
        await self._session.commit()
        return await self._member(workspace_id, member_id)

    async def remove_member(
        self, workspace_id: uuid.UUID, user: User, member_id: uuid.UUID
    ) -> None:
        """Remove someone (owners), or leave (anyone, with ``member_id`` = yourself)."""
        if member_id == user.id:
            await self._access.require(workspace_id, user, WorkspaceRole.VIEWER)
        else:
            await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        membership = await self._membership(workspace_id, member_id)
        if membership.role is WorkspaceRole.OWNER:
            await self._ensure_other_owner(workspace_id)
        await self._workspaces.remove_member(membership)
        await self._session.commit()

    # -- invitations --------------------------------------------------------------------
    async def invite(
        self, workspace_id: uuid.UUID, user: User, email: str, role: WorkspaceRole
    ) -> InviteOutcome:
        """Add an existing account at once, or email an invitation link.

        Raises:
            ConflictError: the person is already a member.
        """
        await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        workspace = await self._live(workspace_id)
        email = email.strip().lower()
        existing = await self._users.get_by_email(email)
        if existing is not None:
            if await self._workspaces.get_membership(workspace_id, existing.id) is not None:
                raise ConflictError(f"{email} is already in this workspace.")
            self._workspaces.add_member(workspace_id, existing.id, role)
            await self._workspaces.revoke_open_invitations(workspace_id, email, utcnow())
            await self._session.commit()
            member = await self._member(workspace_id, existing.id)
            sent = False
            if self._email is not None:
                base = self._require_settings().frontend_url
                sent = await self._email.send_added_to_workspace(
                    to=email,
                    workspace_name=workspace.name,
                    inviter_name=user.full_name,
                    workspace_url=f"{base}/w/{workspace_id}",
                )
            return InviteOutcome(member=member, email_sent=sent)

        settings = self._require_settings()
        now = utcnow()
        await self._workspaces.revoke_open_invitations(workspace_id, email, now)
        token = generate_opaque_token()
        invitation = WorkspaceInvitation(
            workspace_id=workspace_id,
            email=email,
            role=role,
            token_hash=hash_token(token),
            invited_by_id=user.id,
            expires_at=now + timedelta(days=settings.invitation_ttl_days),
        )
        self._workspaces.add_invitation(invitation)
        await self._session.commit()
        invite_url = f"{settings.frontend_url}/invite?token={token}"
        sent = False
        if self._email is not None:
            sent = await self._email.send_invitation(
                to=email,
                workspace_name=workspace.name,
                inviter_name=user.full_name,
                invite_url=invite_url,
            )
        return InviteOutcome(invitation=invitation, invite_url=invite_url, email_sent=sent)

    async def list_invitations(
        self, workspace_id: uuid.UUID, user: User
    ) -> list[WorkspaceInvitation]:
        """Open invitations (owners only)."""
        await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        return await self._workspaces.list_pending_invitations(workspace_id, utcnow())

    async def revoke_invitation(
        self, workspace_id: uuid.UUID, user: User, invitation_id: uuid.UUID
    ) -> None:
        """Cancel an open invitation (owners only)."""
        await self._access.require(workspace_id, user, WorkspaceRole.OWNER)
        invitation = await self._workspaces.get_invitation(workspace_id, invitation_id)
        if invitation is None or invitation.accepted_at or invitation.revoked_at:
            raise NotFoundError("Invitation not found.")
        invitation.revoked_at = utcnow()
        await self._session.commit()

    async def preview_invitation(self, token: str) -> tuple[WorkspaceInvitation, Workspace]:
        """The invitation and workspace behind a link (for the accept page)."""
        invitation = await self._valid_invitation(token, for_update=False)
        return invitation, await self._live(invitation.workspace_id)

    async def accept_invitation(self, token: str, user: User) -> tuple[Workspace, WorkspaceRole]:
        """Join the workspace with the invited role.

        Raises:
            InvalidTokenError: unknown, expired, used or revoked link.
            PermissionDeniedError: signed in with a different email than invited.
        """
        invitation = await self._valid_invitation(token, for_update=True)
        if invitation.email != user.email:
            raise PermissionDeniedError(
                f"This invitation was sent to {invitation.email}. Sign in with that email to "
                "accept it."
            )
        workspace = await self._live(invitation.workspace_id)
        membership = await self._workspaces.get_membership(workspace.id, user.id)
        role = invitation.role
        if membership is None:
            self._workspaces.add_member(workspace.id, user.id, role)
        else:
            role = membership.role  # already a member: keep the existing role
        invitation.accepted_at = utcnow()
        await self._session.commit()
        return workspace, role

    # -- helpers ------------------------------------------------------------------------
    def _require_settings(self) -> Settings:
        if self._settings is None:  # pragma: no cover - wiring error
            raise RuntimeError("WorkspaceService needs settings for this operation")
        return self._settings

    async def _live(self, workspace_id: uuid.UUID) -> Workspace:
        workspace = await self._workspaces.get(workspace_id)
        if workspace is None:
            raise NotFoundError("Subject not found.")
        return workspace

    async def _membership(self, workspace_id: uuid.UUID, member_id: uuid.UUID) -> WorkspaceMember:
        membership = await self._workspaces.get_membership(workspace_id, member_id, for_update=True)
        if membership is None:
            raise NotFoundError("Member not found.")
        return membership

    async def _member(self, workspace_id: uuid.UUID, member_id: uuid.UUID) -> Member:
        for member in await self._workspaces.list_members(workspace_id):
            if member[0].id == member_id:
                return Member(*member)
        raise NotFoundError("Member not found.")  # pragma: no cover - just written

    async def _ensure_other_owner(self, workspace_id: uuid.UUID) -> None:
        if await self._workspaces.count_owners(workspace_id) <= 1:
            raise BadRequestError(LAST_OWNER)

    async def _valid_invitation(self, token: str, *, for_update: bool) -> WorkspaceInvitation:
        invitation = await self._workspaces.get_invitation_by_hash(
            hash_token(token), for_update=for_update
        )
        if (
            invitation is None
            or invitation.accepted_at is not None
            or invitation.revoked_at is not None
            or invitation.expires_at <= utcnow()
        ):
            raise InvalidTokenError("This invitation link is invalid, used or has expired.")
        return invitation
