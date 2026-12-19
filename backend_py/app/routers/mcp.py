from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.deps import CurrentUser, authenticate
from app.core.errors import AppError
from app.schemas.mcp_summary import McpUserSummaryRequest, McpUserSummaryResponse
from app.services.mcp_user_summary import generate_mcp_user_summary

router = APIRouter(prefix="/mcp", tags=["mcp-summary"])


@router.post(
    "/user-summary",
    response_model=McpUserSummaryResponse,
    response_model_by_alias=True,
)
async def mcp_user_summary_route(
    payload: McpUserSummaryRequest,
    _current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> McpUserSummaryResponse:
    """Build a sanitized, biometric-free MCP user summary payload."""
    profile = payload.profile
    if isinstance(profile, list):
        # Match Node src/routes/mcp.ts where JS `typeof [] === 'object'` falls through to the userId check.
        raise AppError(400, "profile.userId is required")
    if not isinstance(profile, dict):
        raise AppError(400, "profile is required")

    user_id = profile.get("userId")
    if not isinstance(user_id, str) or not user_id.strip():
        raise AppError(400, "profile.userId is required")

    result = generate_mcp_user_summary(payload.model_dump(by_alias=True, exclude_none=True))
    return McpUserSummaryResponse.model_validate(result)
