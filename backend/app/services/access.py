"""Workspace authorization. Every document operation goes through here first."""

from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFoundError, PermissionDeniedError
from app.db.models import User, WorkspaceRole
from app.repositories.workspaces import WorkspaceRepository

ROLE_RANK: dict[WorkspaceRole, int] = {
    WorkspaceRole.VIEWER: 0,
    WorkspaceRole.EDITOR: 1,
    WorkspaceRole.OWNER: 2,
}


class WorkspaceAccess:
    """Checks a user's role in a workspace."""

    def __init__(self, session: AsyncSession) -> None:
        self._workspaces = WorkspaceRepository(session)

    async def require(
        self, workspace_id: uuid.UUID, user: User, minimum: WorkspaceRole
    ) -> WorkspaceRole:
        """Return the user's role if it is at least ``minimum``.

        Raises:
            NotFoundError: the user is not a member. Deliberately indistinguishable
                from "no such workspace", so ids cannot be probed.
            PermissionDeniedError: the user is a member with too low a role.
        """
        role = await self._workspaces.get_member_role(workspace_id, user.id)
        if role is None:
            raise NotFoundError("Workspace not found.")
        if ROLE_RANK[role] < ROLE_RANK[minimum]:
            raise PermissionDeniedError(
                f"This action needs the '{minimum.value}' role; you are a '{role.value}'."
            )
        return role
