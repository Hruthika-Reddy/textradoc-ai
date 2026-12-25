"""Workspace management: workspaces, members and invitations."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.db.models import User, WorkspaceInvitation, WorkspaceRole
from app.schemas.auth import Email

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


class WorkspaceCreate(BaseModel):
    """A new workspace; the creator becomes its owner."""

    name: WorkspaceName
    description: Description | None = None


class WorkspaceUpdate(BaseModel):
    """Rename or re-describe; omitted fields stay as they are."""

    name: WorkspaceName | None = None
    description: Description | None = None


class MemberRead(BaseModel):
    """A member and their role."""

    user_id: uuid.UUID
    email: str
    full_name: str
    role: WorkspaceRole
    joined_at: datetime
    is_you: bool

    @classmethod
    def build(
        cls, user: User, role: WorkspaceRole, joined_at: datetime, viewer_id: uuid.UUID
    ) -> MemberRead:
        """From the user row and membership."""
        return cls(
            user_id=user.id,
            email=user.email,
            full_name=user.full_name,
            role=role,
            joined_at=joined_at,
            is_you=user.id == viewer_id,
        )


class MemberUpdate(BaseModel):
    """Change a member's role."""

    role: WorkspaceRole


class InvitationCreate(BaseModel):
    """Invite someone by email. Existing accounts are added at once."""

    email: Email
    role: WorkspaceRole = WorkspaceRole.VIEWER


class InvitationRead(BaseModel):
    """A pending invitation (the token is never shown again)."""

    id: uuid.UUID
    email: str
    role: WorkspaceRole
    expires_at: datetime
    created_at: datetime

    @classmethod
    def build(cls, invitation: WorkspaceInvitation) -> InvitationRead:
        """From the ORM row."""
        return cls(
            id=invitation.id,
            email=invitation.email,
            role=invitation.role,
            expires_at=invitation.expires_at,
            created_at=invitation.created_at,
        )


class InviteResult(BaseModel):
    """``added``: the person already had an account and is now a member.
    ``invited``: an invitation link was created. ``email_sent`` says whether the email
    went out; the owner can pass on ``invite_url`` themselves, which is shown only once."""

    status: Literal["added", "invited"]
    member: MemberRead | None = None
    invitation: InvitationRead | None = None
    invite_url: str | None = None
    email_sent: bool = False


class AcceptInvitation(BaseModel):
    """The token from the invitation link."""

    token: Annotated[str, StringConstraints(min_length=16, max_length=200)]


class InvitationPreview(BaseModel):
    """What the invitation page shows before accepting."""

    workspace_name: str
    role: WorkspaceRole
    email: str
    expires_at: datetime
