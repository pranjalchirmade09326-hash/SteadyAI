from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, require_role
from app.core.errors import AppError
from app.schemas.admin import (
    AdminAgentRunSummary,
    AdminCoachAssignmentRequest,
    AdminCoachAssignmentResponse,
    AdminDeleteCoachAssignmentRequest,
    AdminUpdateRoleRequest,
    AdminUpdateRoleResponse,
)
from app.services.admin import (
    deactivate_coach_assignment,
    list_agentops_runs,
    update_user_role,
    upsert_coach_assignment,
)

router = APIRouter(tags=["admin"])


@router.get(
    "/admin/agentops/runs",
    status_code=200,
    response_model=list[AdminAgentRunSummary],
    response_model_by_alias=True,
)
async def get_agentops_runs(
    _admin: Annotated[CurrentUser, Depends(require_role("ADMIN"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> list[AdminAgentRunSummary]:
    """List latest 20 AgentRun records with sensitive input/output fields masked."""
    return await list_agentops_runs(db)


@router.post(
    "/admin/users/{user_id}/role",
    status_code=200,
    response_model=AdminUpdateRoleResponse,
    response_model_by_alias=True,
)
async def post_update_user_role(
    user_id: str,
    payload: AdminUpdateRoleRequest,
    _admin: Annotated[CurrentUser, Depends(require_role("ADMIN"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminUpdateRoleResponse:
    """Update a user's role (ADMIN only; resolves Q17)."""
    return await update_user_role(db, user_id=user_id, new_role=payload.role)


@router.post(
    "/admin/coach-assignments",
    status_code=200,
    response_model=AdminCoachAssignmentResponse,
    response_model_by_alias=True,
)
async def post_coach_assignment(
    payload: AdminCoachAssignmentRequest,
    _admin: Annotated[CurrentUser, Depends(require_role("ADMIN"))],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AdminCoachAssignmentResponse:
    """Upsert an ACTIVE CoachAssignment between a COACH user and a MEMBER user (closes F13)."""
    return await upsert_coach_assignment(db, payload)


@router.delete(
    "/admin/coach-assignments",
    status_code=200,
    response_model=AdminCoachAssignmentResponse,
    response_model_by_alias=True,
)
async def delete_coach_assignment(
    _admin: Annotated[CurrentUser, Depends(require_role("ADMIN"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    payload: Annotated[AdminDeleteCoachAssignmentRequest | None, Body()] = None,
    coach_id: Annotated[str | None, Query(alias="coachId")] = None,
    member_id: Annotated[str | None, Query(alias="memberId")] = None,
) -> AdminCoachAssignmentResponse:
    """Deactivate a CoachAssignment to INACTIVE via JSON body or query params (closes F13)."""
    resolved_coach_id = (payload.coach_id if payload and payload.coach_id else coach_id) or ""
    resolved_member_id = (payload.member_id if payload and payload.member_id else member_id) or ""
    if not resolved_coach_id.strip() or not resolved_member_id.strip():
        raise AppError(400, "Bad Request", "coachId and memberId are required")

    return await deactivate_coach_assignment(
        db,
        coach_id=resolved_coach_id.strip(),
        member_id=resolved_member_id.strip(),
    )
