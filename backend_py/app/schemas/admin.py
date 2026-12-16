from __future__ import annotations

from typing import Any

from app.models.enums import AgentEventType, AgentRunStatus, CoachAssignmentStatus, UserRole
from app.schemas.common import CamelModel, JsDatetime


class AdminAgentDefinitionSummary(CamelModel):
    """AgentDefinition block nested in AgentRun responses."""

    id: str
    agent_id: str
    description: str | None = None
    version: str
    created_at: JsDatetime
    updated_at: JsDatetime


class AdminAgentEventSummary(CamelModel):
    """AgentEvent entry nested in AgentRun responses."""

    id: str
    run_id: str
    type: AgentEventType
    payload: dict[str, Any] | list[Any] | None = None
    created_at: JsDatetime


class AdminAgentRunSummary(CamelModel):
    """Masked AgentRun summary matching src/routes/admin/agentops.ts."""

    id: str
    agent_definition_id: str
    user_id: str
    status: AgentRunStatus
    input: str
    output: Any = None
    error: str | None = None
    started_at: JsDatetime
    ended_at: JsDatetime | None = None
    created_at: JsDatetime
    updated_at: JsDatetime
    agent_definition: AdminAgentDefinitionSummary
    events: list[AdminAgentEventSummary]


class AdminUpdateRoleRequest(CamelModel):
    """Request payload for POST /api/admin/users/{id}/role."""

    role: UserRole


class AdminUpdatedUserPayload(CamelModel):
    """Updated user and workspace role summary."""

    id: str
    email: str
    display_name: str | None = None
    role: UserRole
    workspace_id: str


class AdminUpdateRoleResponse(CamelModel):
    """Response payload for POST /api/admin/users/{id}/role."""

    user: AdminUpdatedUserPayload


class AdminCoachAssignmentRequest(CamelModel):
    """Request payload for POST /api/admin/coach-assignments."""

    coach_id: str
    member_id: str
    workspace_id: str | None = None


class AdminDeleteCoachAssignmentRequest(CamelModel):
    """Optional JSON body for DELETE /api/admin/coach-assignments."""

    coach_id: str | None = None
    member_id: str | None = None


class AdminCoachAssignmentPayload(CamelModel):
    """Serialized CoachAssignment row."""

    id: str
    coach_id: str
    member_id: str
    workspace_id: str | None = None
    status: CoachAssignmentStatus
    assigned_at: JsDatetime
    created_at: JsDatetime
    updated_at: JsDatetime


class AdminCoachAssignmentResponse(CamelModel):
    """Response wrapper for admin coach assignment mutations."""

    assignment: AdminCoachAssignmentPayload
