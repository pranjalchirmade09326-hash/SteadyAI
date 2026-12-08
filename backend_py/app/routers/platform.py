from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, resolve_user_workspace
from app.core.errors import AppError
from app.models.enums import UserRole
from app.models.user import User, Workspace
from app.schemas.platform import PlatformContextResponse, PlatformUserIdentity, PlatformWorkspaceInfo

router = APIRouter(tags=["platform"])

ENABLED_MODULES = [
    "HOME",
    "COACHING",
    "WORKOUTS",
    "NUTRITION",
    "REPORTS",
    "COMMUNITY",
    "STORE",
    "SETTINGS",
]


@router.get(
    "/platform/context",
    status_code=200,
    response_model=PlatformContextResponse,
    response_model_by_alias=True,
)
async def get_platform_context(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> PlatformContextResponse:
    """Return authenticated user identity, active workspace summary, and enabled modules."""
    try:
        uid = uuid.UUID(current_user.user_id)
    except ValueError as exc:
        raise AppError(404, "User not found") from exc

    user = await db.scalar(select(User).where(User.id == uid).limit(1))
    if user is None:
        raise AppError(404, "User not found")

    workspace_id, role_str = await resolve_user_workspace(db, str(user.id))
    workspace_name = await db.scalar(select(Workspace.name).where(Workspace.id == workspace_id).limit(1))

    return PlatformContextResponse(
        user_identity=PlatformUserIdentity(
            id=str(user.id),
            email=user.email,
            display_name=user.display_name,
            onboarding_completed=user.onboarding_completed,
        ),
        workspace=PlatformWorkspaceInfo(
            id=workspace_id,
            name=workspace_name or f"{user.display_name or 'User'}'s Personal Space",
            role=UserRole(role_str),
        ),
        enabled_modules=list(ENABLED_MODULES),
    )
