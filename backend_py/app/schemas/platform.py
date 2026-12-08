from __future__ import annotations

from app.models.enums import UserRole
from app.schemas.common import CamelModel


class PlatformUserIdentity(CamelModel):
    """User identity block returned by GET /api/platform/context."""

    id: str
    email: str
    display_name: str | None = None
    onboarding_completed: bool


class PlatformWorkspaceInfo(CamelModel):
    """Active workspace summary returned by GET /api/platform/context."""

    id: str
    name: str
    role: UserRole


class PlatformContextResponse(CamelModel):
    """Response payload mirroring src/types/platform.ts PlatformContext."""

    user_identity: PlatformUserIdentity
    workspace: PlatformWorkspaceInfo
    enabled_modules: list[str]
