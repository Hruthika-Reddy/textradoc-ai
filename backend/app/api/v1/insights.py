"""Document insights: overview (automatic) and study aids (on demand)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.api.deps import CurrentUser, InsightServiceDep, rate_limit
from app.db.models import InsightKind
from app.schemas.common import error_responses
from app.schemas.insights import InsightList, InsightRead

router = APIRouter(
    prefix="/workspaces/{workspace_id}/documents/{document_id}/insights", tags=["insights"]
)


@router.get("", responses=error_responses(401, 404), summary="A document's insights")
async def list_insights(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    user: CurrentUser,
    service: InsightServiceDep,
) -> InsightList:
    items, generating = await service.list_insights(workspace_id, document_id, user)
    return InsightList(items=[InsightRead.build(i) for i in items], generating=generating)


@router.post(
    "/{kind}",
    dependencies=[Depends(rate_limit("generate"))],
    responses=error_responses(401, 403, 404, 409, 422, 503),
    summary="Generate an insight now (summary regenerates the whole overview)",
)
async def generate_insight(
    workspace_id: uuid.UUID,
    document_id: uuid.UUID,
    kind: InsightKind,
    user: CurrentUser,
    service: InsightServiceDep,
) -> InsightList:
    items = await service.generate(workspace_id, document_id, user, kind)
    return InsightList(items=[InsightRead.build(i) for i in items], generating=False)
