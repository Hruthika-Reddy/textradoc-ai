"""Workspace persistence."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import case, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import User, Workspace, WorkspaceInvitation, WorkspaceMember, WorkspaceRole


class WorkspaceRepository:
    """Workspaces and their memberships."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create_with_owner(
        self, *, name: str, owner_id: uuid.UUID, description: str | None = None
    ) -> Workspace:
        """Insert a workspace and the owner's membership row."""
        workspace = Workspace(name=name, owner_id=owner_id, description=description)
        self._session.add(workspace)
        await self._session.flush()
        self._session.add(
            WorkspaceMember(workspace_id=workspace.id, user_id=owner_id, role=WorkspaceRole.OWNER)
        )
        return workspace

    async def get(self, workspace_id: uuid.UUID) -> Workspace | None:
        """A live workspace."""
        result = await self._session.execute(
            select(Workspace).where(Workspace.id == workspace_id, Workspace.deleted_at.is_(None))
        )
        return result.scalar_one_or_none()

    async def get_member_role(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID
    ) -> WorkspaceRole | None:
        """The user's role in a live workspace, or None if they are not a member."""
        result = await self._session.execute(
            select(WorkspaceMember.role)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == user_id,
                Workspace.deleted_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def list_for_user(self, user_id: uuid.UUID) -> list[tuple[Workspace, WorkspaceRole]]:
        """Every live workspace the user belongs to, oldest first."""
        result = await self._session.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user_id, Workspace.deleted_at.is_(None))
            .order_by(Workspace.created_at)
        )
        return [(workspace, role) for workspace, role in result.all()]

    async def count_owned(self, user_id: uuid.UUID) -> int:
        """Live workspaces the user owns."""
        result = await self._session.execute(
            select(func.count())
            .select_from(WorkspaceMember)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(
                WorkspaceMember.user_id == user_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
                Workspace.deleted_at.is_(None),
            )
        )
        return int(result.scalar_one())

    # -- members ------------------------------------------------------------------
    async def list_members(
        self, workspace_id: uuid.UUID
    ) -> list[tuple[User, WorkspaceRole, datetime]]:
        """Members with their role and join date, owners first then by name."""
        rank = case(
            (WorkspaceMember.role == WorkspaceRole.OWNER, 0),
            (WorkspaceMember.role == WorkspaceRole.EDITOR, 1),
            else_=2,
        )
        result = await self._session.execute(
            select(User, WorkspaceMember.role, WorkspaceMember.created_at)
            .join(WorkspaceMember, WorkspaceMember.user_id == User.id)
            .where(WorkspaceMember.workspace_id == workspace_id, User.deleted_at.is_(None))
            .order_by(rank, func.lower(User.full_name), User.email)
        )
        return [(user, role, joined) for user, role, joined in result.tuples()]

    async def get_membership(
        self, workspace_id: uuid.UUID, user_id: uuid.UUID, *, for_update: bool = False
    ) -> WorkspaceMember | None:
        """The membership row (locked when changing roles, so owner counts stay right)."""
        stmt = select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id, WorkspaceMember.user_id == user_id
        )
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def count_owners(self, workspace_id: uuid.UUID) -> int:
        """Owners of the workspace, with their rows locked for the transaction."""
        rows = await self._session.execute(
            select(WorkspaceMember.id)
            .where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.role == WorkspaceRole.OWNER,
            )
            .with_for_update()
        )
        return len(rows.all())

    def add_member(self, workspace_id: uuid.UUID, user_id: uuid.UUID, role: WorkspaceRole) -> None:
        """Stage a membership."""
        self._session.add(WorkspaceMember(workspace_id=workspace_id, user_id=user_id, role=role))

    async def remove_member(self, member: WorkspaceMember) -> None:
        """Delete a membership."""
        await self._session.delete(member)

    # -- invitations ----------------------------------------------------------------
    def add_invitation(self, invitation: WorkspaceInvitation) -> None:
        """Stage an invitation."""
        self._session.add(invitation)

    async def list_pending_invitations(
        self, workspace_id: uuid.UUID, now: datetime
    ) -> list[WorkspaceInvitation]:
        """Open, unexpired invitations, newest first."""
        result = await self._session.execute(
            select(WorkspaceInvitation)
            .where(
                WorkspaceInvitation.workspace_id == workspace_id,
                WorkspaceInvitation.accepted_at.is_(None),
                WorkspaceInvitation.revoked_at.is_(None),
                WorkspaceInvitation.expires_at > now,
            )
            .order_by(WorkspaceInvitation.created_at.desc())
        )
        return list(result.scalars().all())

    async def get_invitation(
        self, workspace_id: uuid.UUID, invitation_id: uuid.UUID
    ) -> WorkspaceInvitation | None:
        """One invitation of the workspace."""
        result = await self._session.execute(
            select(WorkspaceInvitation).where(
                WorkspaceInvitation.workspace_id == workspace_id,
                WorkspaceInvitation.id == invitation_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_invitation_by_hash(
        self, token_hash: str, *, for_update: bool = False
    ) -> WorkspaceInvitation | None:
        """Look an invitation up by its token hash."""
        stmt = select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == token_hash)
        if for_update:
            stmt = stmt.with_for_update()
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def revoke_open_invitations(
        self, workspace_id: uuid.UUID, email: str, now: datetime
    ) -> None:
        """Close any open invitation for the address (a new one replaces it)."""
        await self._session.execute(
            update(WorkspaceInvitation)
            .where(
                WorkspaceInvitation.workspace_id == workspace_id,
                WorkspaceInvitation.email == email,
                WorkspaceInvitation.accepted_at.is_(None),
                WorkspaceInvitation.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
