from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError
from app.models.agent import AgentRun
from app.models.base import utcnow
from app.models.enums import CoachAssignmentStatus, UserRole
from app.models.user import CoachAssignment, User, Workspace, WorkspaceMember
from app.schemas.admin import (
    AdminAgentDefinitionSummary,
    AdminAgentEventSummary,
    AdminAgentRunSummary,
    AdminCoachAssignmentPayload,
    AdminCoachAssignmentRequest,
    AdminCoachAssignmentResponse,
    AdminUpdatedUserPayload,
    AdminUpdateRoleResponse,
)


async def list_agentops_runs(db: AsyncSession, *, limit: int = 20) -> list[AdminAgentRunSummary]:
    """Return latest AgentRun summaries with input/output/error masked."""
    runs = list(
        (
            await db.scalars(
                select(AgentRun)
                .options(selectinload(AgentRun.agent_definition), selectinload(AgentRun.events))
                .order_by(AgentRun.created_at.desc())
                .limit(limit)
            )
        ).all()
    )

    summaries: list[AdminAgentRunSummary] = []
    for run in runs:
        sorted_events = sorted(run.events, key=lambda evt: evt.created_at)
        masked_output: Any = "Summary available" if isinstance(run.output, (dict, list)) else run.output
        masked_error = "Error summary available" if run.error is not None else None
        summaries.append(
            AdminAgentRunSummary(
                id=run.id,
                agent_definition_id=run.agent_definition_id,
                user_id=str(run.user_id),
                status=run.status,
                input="Sensitive input masked",
                output=masked_output,
                error=masked_error,
                started_at=run.started_at,
                ended_at=run.ended_at,
                created_at=run.created_at,
                updated_at=run.updated_at,
                agent_definition=AdminAgentDefinitionSummary(
                    id=run.agent_definition.id,
                    agent_id=run.agent_definition.agent_id,
                    description=run.agent_definition.description,
                    version=run.agent_definition.version,
                    created_at=run.agent_definition.created_at,
                    updated_at=run.agent_definition.updated_at,
                ),
                events=[
                    AdminAgentEventSummary(
                        id=evt.id,
                        run_id=evt.run_id,
                        type=evt.type,
                        payload=evt.payload,
                        created_at=evt.created_at,
                    )
                    for evt in sorted_events
                ],
            )
        )
    return summaries


async def update_user_role(db: AsyncSession, *, user_id: str, new_role: UserRole) -> AdminUpdateRoleResponse:
    """Promote or update a user's platform and workspace role inside a single transaction."""
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise AppError(404, "Not Found", "User not found") from exc

    user = await db.scalar(select(User).where(User.id == uid).limit(1))
    if user is None:
        raise AppError(404, "Not Found", "User not found")

    user.role = new_role

    first_membership = await db.scalar(
        select(WorkspaceMember).where(WorkspaceMember.user_id == uid).order_by(WorkspaceMember.created_at.asc()).limit(1)
    )
    if first_membership is not None:
        await db.execute(update(WorkspaceMember).where(WorkspaceMember.user_id == uid).values(role=new_role))
        workspace_id = first_membership.workspace_id
    else:
        workspace = Workspace(
            id=str(uuid.uuid4()),
            name=f"{user.display_name or 'User'}'s Personal Space",
            owner_id=uid,
        )
        db.add(workspace)
        await db.flush()
        db.add(
            WorkspaceMember(
                id=str(uuid.uuid4()),
                workspace_id=workspace.id,
                user_id=uid,
                role=new_role,
            )
        )
        workspace_id = workspace.id

    await db.commit()
    return AdminUpdateRoleResponse(
        user=AdminUpdatedUserPayload(
            id=str(user.id),
            email=user.email,
            display_name=user.display_name,
            role=new_role,
            workspace_id=workspace_id,
        )
    )


async def _resolve_effective_role(db: AsyncSession, user: User) -> UserRole:
    member_role = await db.scalar(
        select(WorkspaceMember.role)
        .where(WorkspaceMember.user_id == user.id)
        .order_by(WorkspaceMember.created_at.asc())
        .limit(1)
    )
    return member_role if member_role is not None else user.role


def _to_assignment_payload(row: CoachAssignment) -> AdminCoachAssignmentPayload:
    return AdminCoachAssignmentPayload(
        id=str(row.id),
        coach_id=str(row.coach_id),
        member_id=str(row.member_id),
        workspace_id=row.workspace_id,
        status=row.status,
        assigned_at=row.assigned_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def upsert_coach_assignment(
    db: AsyncSession,
    payload: AdminCoachAssignmentRequest,
) -> AdminCoachAssignmentResponse:
    """Create or reactivate a CoachAssignment after checking existence and COACH/MEMBER roles."""
    try:
        coach_uid = uuid.UUID(payload.coach_id)
        member_uid = uuid.UUID(payload.member_id)
    except ValueError as exc:
        raise AppError(404, "Not Found", "User not found") from exc

    coach = await db.scalar(select(User).where(User.id == coach_uid).limit(1))
    member = await db.scalar(select(User).where(User.id == member_uid).limit(1))
    if coach is None or member is None:
        raise AppError(404, "Not Found", "Coach or member user not found")

    coach_role = await _resolve_effective_role(db, coach)
    if coach_role != UserRole.COACH:
        raise AppError(400, "Bad Request", "Assigned coach user must have COACH role")

    member_role = await _resolve_effective_role(db, member)
    if member_role != UserRole.MEMBER:
        raise AppError(400, "Bad Request", "Assigned member user must have MEMBER role")

    if payload.workspace_id is not None:
        ws_exists = await db.scalar(select(Workspace.id).where(Workspace.id == payload.workspace_id).limit(1))
        if ws_exists is None:
            raise AppError(404, "Not Found", "Workspace not found")

    now = utcnow()
    update_set: dict[str, Any] = {
        "status": CoachAssignmentStatus.ACTIVE,
        "updatedAt": now.replace(tzinfo=None),
    }
    if payload.workspace_id is not None:
        update_set["workspaceId"] = payload.workspace_id

    stmt = (
        pg_insert(CoachAssignment)
        .values(
            id=uuid.uuid4(),
            coach_id=coach_uid,
            member_id=member_uid,
            workspace_id=payload.workspace_id,
            status=CoachAssignmentStatus.ACTIVE,
            assigned_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(index_elements=["coachId", "memberId"], set_=update_set)
        .returning(CoachAssignment.id)
    )
    assignment_id = await db.scalar(stmt)
    await db.commit()

    row = await db.scalar(select(CoachAssignment).where(CoachAssignment.id == assignment_id).limit(1))
    assert row is not None
    return AdminCoachAssignmentResponse(assignment=_to_assignment_payload(row))


async def deactivate_coach_assignment(
    db: AsyncSession,
    *,
    coach_id: str,
    member_id: str,
) -> AdminCoachAssignmentResponse:
    """Deactivate an existing CoachAssignment row to INACTIVE."""
    try:
        coach_uid = uuid.UUID(coach_id)
        member_uid = uuid.UUID(member_id)
    except ValueError as exc:
        raise AppError(404, "Not Found", "Coach assignment not found") from exc

    row = await db.scalar(
        select(CoachAssignment)
        .where(CoachAssignment.coach_id == coach_uid, CoachAssignment.member_id == member_uid)
        .limit(1)
    )
    if row is None:
        raise AppError(404, "Not Found", "Coach assignment not found")

    row.status = CoachAssignmentStatus.INACTIVE
    await db.commit()
    await db.refresh(row)
    return AdminCoachAssignmentResponse(assignment=_to_assignment_payload(row))
