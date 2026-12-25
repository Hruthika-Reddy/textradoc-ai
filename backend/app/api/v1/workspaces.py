"""Workspaces, members and invitations."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import CurrentUser, WorkspaceServiceDep, rate_limit
from app.db.models import WorkspaceRole
from app.schemas.common import error_responses
from app.schemas.document import WorkspaceRead
from app.schemas.workspace import (
    AcceptInvitation,
    InvitationCreate,
    InvitationPreview,
    InvitationRead,
    InviteResult,
    MemberRead,
    MemberUpdate,
    WorkspaceCreate,
    WorkspaceUpdate,
)
from app.services.workspaces import Member

router = APIRouter(prefix="/workspaces", tags=["workspaces"])
invitations_router = APIRouter(prefix="/invitations", tags=["workspaces"])


def _member(member: Member, viewer: uuid.UUID) -> MemberRead:
    return MemberRead.build(member.user, member.role, member.joined_at, viewer)


@router.get("", responses=error_responses(401), summary="Workspaces I belong to")
async def list_workspaces(user: CurrentUser, service: WorkspaceServiceDep) -> list[WorkspaceRead]:
    return [WorkspaceRead.build(ws, role) for ws, role in await service.list_for_user(user)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 401, 422),
    summary="Create a workspace (you become its owner)",
)
async def create_workspace(
    body: WorkspaceCreate, user: CurrentUser, service: WorkspaceServiceDep
) -> WorkspaceRead:
    workspace = await service.create(user, body.name, body.description)
    return WorkspaceRead.build(workspace, WorkspaceRole.OWNER)


@router.get("/{workspace_id}", responses=error_responses(401, 404), summary="One workspace")
async def get_workspace(
    workspace_id: uuid.UUID, user: CurrentUser, service: WorkspaceServiceDep
) -> WorkspaceRead:
    return WorkspaceRead.build(*await service.get(workspace_id, user))


@router.patch(
    "/{workspace_id}",
    responses=error_responses(401, 403, 404, 422),
    summary="Rename or describe a workspace (owners)",
)
async def update_workspace(
    workspace_id: uuid.UUID, body: WorkspaceUpdate, user: CurrentUser, service: WorkspaceServiceDep
) -> WorkspaceRead:
    workspace, role = await service.update(
        workspace_id, user, name=body.name, description=body.description
    )
    return WorkspaceRead.build(workspace, role)


@router.delete(
    "/{workspace_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 403, 404),
    summary="Delete a workspace (owners)",
)
async def delete_workspace(
    workspace_id: uuid.UUID, user: CurrentUser, service: WorkspaceServiceDep
) -> None:
    await service.delete(workspace_id, user)


@router.get(
    "/{workspace_id}/members", responses=error_responses(401, 404), summary="Workspace members"
)
async def list_members(
    workspace_id: uuid.UUID, user: CurrentUser, service: WorkspaceServiceDep
) -> list[MemberRead]:
    return [_member(m, user.id) for m in await service.list_members(workspace_id, user)]


@router.patch(
    "/{workspace_id}/members/{user_id}",
    responses=error_responses(400, 401, 403, 404, 422),
    summary="Change a member's role (owners)",
)
async def change_role(
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberUpdate,
    user: CurrentUser,
    service: WorkspaceServiceDep,
) -> MemberRead:
    return _member(await service.change_role(workspace_id, user, user_id, body.role), user.id)


@router.delete(
    "/{workspace_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(400, 401, 403, 404),
    summary="Remove a member (owners), or leave (your own id)",
)
async def remove_member(
    workspace_id: uuid.UUID, user_id: uuid.UUID, user: CurrentUser, service: WorkspaceServiceDep
) -> None:
    await service.remove_member(workspace_id, user, user_id)


@router.post(
    "/{workspace_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(401, 403, 404, 409, 422, 429),
    dependencies=[Depends(rate_limit("invite"))],
    summary="Invite by email (existing accounts are added at once)",
)
async def invite(
    workspace_id: uuid.UUID, body: InvitationCreate, user: CurrentUser, service: WorkspaceServiceDep
) -> InviteResult:
    outcome = await service.invite(workspace_id, user, str(body.email), body.role)
    if outcome.member is not None:
        return InviteResult(
            status="added",
            member=_member(outcome.member, user.id),
            email_sent=outcome.email_sent,
        )
    assert outcome.invitation is not None  # noqa: S101 - one of the two is always set
    return InviteResult(
        status="invited",
        invitation=InvitationRead.build(outcome.invitation),
        invite_url=outcome.invite_url,
        email_sent=outcome.email_sent,
    )


@router.get(
    "/{workspace_id}/invitations",
    responses=error_responses(401, 403, 404),
    summary="Pending invitations (owners)",
)
async def list_invitations(
    workspace_id: uuid.UUID,
    user: CurrentUser,
    service: WorkspaceServiceDep,
) -> list[InvitationRead]:
    return [InvitationRead.build(i) for i in await service.list_invitations(workspace_id, user)]


@router.delete(
    "/{workspace_id}/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(401, 403, 404),
    summary="Revoke an invitation (owners)",
)
async def revoke_invitation(
    workspace_id: uuid.UUID,
    invitation_id: uuid.UUID,
    user: CurrentUser,
    service: WorkspaceServiceDep,
) -> None:
    await service.revoke_invitation(workspace_id, user, invitation_id)


@invitations_router.get(
    "/preview",
    responses=error_responses(400, 401),
    summary="Who invited you where (before accepting)",
)
async def preview_invitation(
    user: CurrentUser,
    service: WorkspaceServiceDep,
    token: str = Query(min_length=16, max_length=200),
) -> InvitationPreview:
    invitation, workspace = await service.preview_invitation(token)
    return InvitationPreview(
        workspace_name=workspace.name,
        role=invitation.role,
        email=invitation.email,
        expires_at=invitation.expires_at,
    )


@invitations_router.post(
    "/accept",
    responses=error_responses(400, 401, 403, 404),
    summary="Join a workspace from an invitation link",
)
async def accept_invitation(
    body: AcceptInvitation, user: CurrentUser, service: WorkspaceServiceDep
) -> WorkspaceRead:
    return WorkspaceRead.build(*await service.accept_invitation(body.token, user))
