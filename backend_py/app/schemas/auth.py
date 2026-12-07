from __future__ import annotations

from typing import Any

from app.models.enums import UserRole
from app.schemas.common import CamelModel


class RegisterRequest(CamelModel):
    """Registration payload accepting optional client role (always forced to MEMBER server-side)."""

    email: str | None = None
    password: Any = None
    name: str | None = None
    role: str | None = None


class LoginRequest(CamelModel):
    """Password-required login request payload."""

    email: str | None = None
    password: Any = None


class GoogleCallbackRequest(CamelModel):
    """Google sign-in payload accepting either {code, redirectUri} or {idToken}."""

    code: str | None = None
    redirect_uri: str | None = None
    id_token: str | None = None


class AuthUserPayload(CamelModel):
    """User summary returned by register and login."""

    id: str
    email: str
    name: str
    display_name: str
    role: UserRole


class AuthMeUserPayload(CamelModel):
    """Authenticated user profile with active workspaceId returned by /auth/me."""

    id: str
    email: str
    name: str
    display_name: str
    role: UserRole
    workspace_id: str


class AuthTokenResponse(CamelModel):
    """Response payload containing signed JWT and user summary."""

    token: str
    user: AuthUserPayload


class AuthMeResponse(CamelModel):
    """Response payload for GET /api/auth/me."""

    user: AuthMeUserPayload


class GoogleCallbackResponse(CamelModel):
    """Response payload for POST /api/auth/google/callback."""

    token: str
    user_id: str
