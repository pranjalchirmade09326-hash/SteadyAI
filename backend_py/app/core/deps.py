from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from typing import Annotated, Any

import httpx
from fastapi import Depends, HTTPException, Request
from jwt import PyJWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.db import get_session_factory
from app.core.security import verify_jwt
from app.models.enums import UserRole
from app.models.user import User, Workspace, WorkspaceMember


def get_app_settings(request: Request) -> Settings:
    """Return app-bound Settings if attached via create_app, else cached global Settings."""
    app_obj = request.scope.get("app")
    app_state = getattr(app_obj, "state", None)
    state_settings = getattr(app_state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


def get_http_client(request: Request) -> httpx.AsyncClient | None:
    """Return the lifespan-managed shared httpx.AsyncClient if initialized."""
    app_obj = request.scope.get("app")
    app_state = getattr(app_obj, "state", None)
    client = getattr(app_state, "http_client", None)
    return client if isinstance(client, httpx.AsyncClient) else None

logger = logging.getLogger(__name__)

VALID_USER_ROLES = frozenset({"MEMBER", "COACH", "ADMIN"})


@dataclass(slots=True)
class CurrentUser:
    """Authenticated caller identity extracted from JWT or gated dev headers."""

    user_id: str
    email: str | None = None
    role: str | None = None
    workspace_id: str | None = None


def _extract_bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization")
    if not header:
        return None
    scheme, sep, token = header.partition(" ")
    if not sep or scheme != "Bearer" or not token.strip():
        return None
    return token.strip()


def _apply_dev_header_auth(request: Request, settings: Settings) -> CurrentUser | None:
    if (
        settings.app_env == "production"
        or os.environ.get("APP_ENV") == "production"
        or os.environ.get("NODE_ENV") == "production"
        or not settings.allow_dev_auth
    ):
        return None

    raw_user_id = request.headers.get("x-test-user-id", "").strip()
    if not raw_user_id:
        return None

    raw_email = request.headers.get("x-test-user-email")
    email = raw_email.strip() if isinstance(raw_email, str) and raw_email.strip() else None

    raw_role = request.headers.get("x-test-user-role", "").strip().upper()
    role = raw_role if raw_role in VALID_USER_ROLES else None

    return CurrentUser(user_id=raw_user_id, email=email, role=role)


async def _is_user_active(user_id: str) -> bool:
    """Mirror Node src/middleware/auth.ts: reject missing or deactivated users."""
    try:
        uid = uuid.UUID(user_id)
    except ValueError:
        return False

    factory = get_session_factory()
    async with factory() as session:
        row = await session.execute(
            select(User.id, User.deactivated_at).where(User.id == uid).limit(1)
        )
        found = row.first()
    return found is not None and found[1] is None


async def authenticate(request: Request) -> CurrentUser:
    """Require a valid Bearer JWT or gated dev-header identity."""
    settings = get_app_settings(request)
    dev_user = _apply_dev_header_auth(request, settings)
    if dev_user is not None:
        return dev_user

    token = _extract_bearer_token(request)
    if token is None:
        raise HTTPException(status_code=401, detail={"error": "Missing Bearer token"})

    try:
        claims = verify_jwt(token, secret=settings.jwt_secret)
    except (PyJWTError, ValueError) as exc:
        logger.warning("Auth failed: %s", exc)
        raise HTTPException(status_code=401, detail={"error": "Unauthorized"}) from exc

    if not await _is_user_active(claims.sub):
        raise HTTPException(status_code=401, detail={"error": "Unauthorized"})

    return CurrentUser(
        user_id=claims.sub,
        email=claims.email,
        role=claims.role,
        workspace_id=claims.workspace_id,
    )


async def optional_auth(request: Request) -> CurrentUser | None:
    """Resolve authenticated identity when provided; continue as None otherwise."""
    settings = get_app_settings(request)
    dev_user = _apply_dev_header_auth(request, settings)
    if dev_user is not None:
        return dev_user

    token = _extract_bearer_token(request)
    if token is None:
        return None

    try:
        claims = verify_jwt(token, secret=settings.jwt_secret)
    except (PyJWTError, ValueError) as exc:
        logger.warning("Optional auth failed, continuing as unauthenticated: %s", exc)
        return None

    if not await _is_user_active(claims.sub):
        logger.warning("Optional auth rejected for inactive account %s", claims.sub)
        return None

    return CurrentUser(
        user_id=claims.sub,
        email=claims.email,
        role=claims.role,
        workspace_id=claims.workspace_id,
    )


async def resolve_user_workspace(session: AsyncSession, user_id: str) -> tuple[str, str]:
    """Resolve user's first workspace membership role, creating a personal workspace if absent."""
    uid = uuid.UUID(user_id)
    member = await session.scalar(
        select(WorkspaceMember).where(WorkspaceMember.user_id == uid).limit(1),
    )
    if member is not None:
        return member.workspace_id, member.role.value

    user = await session.scalar(select(User).where(User.id == uid).limit(1))
    if user is None:
        raise ValueError("User not found for workspace resolution")

    display_name = user.display_name or "User"
    workspace = Workspace(
        id=str(uuid.uuid4()),
        name=f"{display_name}'s Personal Space",
        owner_id=uid,
    )
    membership = WorkspaceMember(
        id=str(uuid.uuid4()),
        workspace_id=workspace.id,
        user_id=uid,
        role=UserRole.MEMBER,
    )
    session.add_all([workspace, membership])
    await session.commit()
    return workspace.id, UserRole.MEMBER.value


def require_role(*roles: str) -> Callable[[CurrentUser], Coroutine[Any, Any, CurrentUser]]:
    """Dependency enforcing role membership with ADMIN superuser bypass and workspace fallback."""

    async def _role_dependency(user: Annotated[CurrentUser, Depends(authenticate)]) -> CurrentUser:
        role = user.role
        if not role:
            try:
                factory = get_session_factory()
                async with factory() as session:
                    workspace_id, resolved_role = await resolve_user_workspace(session, user.user_id)
            except Exception as exc:
                logger.warning("Failed to resolve workspace role for user %s: %s", user.user_id, exc)
                raise HTTPException(
                    status_code=401,
                    detail={"error": "Unauthorized", "message": "User not found or invalid workspace"},
                ) from exc
            user.workspace_id = workspace_id
            user.role = resolved_role
            role = resolved_role

        if role == "ADMIN":
            return user

        if roles and role not in roles:
            raise HTTPException(
                status_code=403,
                detail={"error": "Forbidden", "message": "Insufficient role permissions"},
            )

        return user

    return _role_dependency


def require_assigned_coach(
    param_name: str = "id",
) -> Callable[[Request, CurrentUser], Coroutine[Any, Any, CurrentUser]]:
    """Dependency verifying that the caller is an ADMIN or COACH with an ACTIVE CoachAssignment for path member."""

    async def _assigned_coach_dependency(
        request: Request,
        user: Annotated[CurrentUser, Depends(authenticate)],
    ) -> CurrentUser:
        from sqlalchemy import select

        from app.core.db import get_session_factory
        from app.models.enums import CoachAssignmentStatus
        from app.models.user import CoachAssignment

        member_id = request.path_params.get(param_name)
        if not isinstance(member_id, str) or not member_id:
            raise HTTPException(
                status_code=400,
                detail={"error": "Bad Request", "message": f"Missing required route parameter: {param_name}"},
            )

        role = user.role
        if not role:
            try:
                uuid.UUID(user.user_id)
            except ValueError as exc:
                raise HTTPException(status_code=401, detail={"error": "Invalid user identity"}) from exc

            factory = get_session_factory()
            async with factory() as session:
                _, resolved_role = await resolve_user_workspace(session, user.user_id)
            role = resolved_role

        if role == "ADMIN":
            return user

        if role != "COACH":
            raise HTTPException(
                status_code=403,
                detail={"error": "Forbidden", "message": "Insufficient role permissions"},
            )

        try:
            coach_uuid = uuid.UUID(user.user_id)
            member_uuid = uuid.UUID(member_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=403,
                detail={"error": "Forbidden", "message": "Member not assigned to this coach"},
            ) from exc

        factory = get_session_factory()
        async with factory() as session:
            assignment = await session.scalar(
                select(CoachAssignment.id)
                .where(
                    CoachAssignment.coach_id == coach_uuid,
                    CoachAssignment.member_id == member_uuid,
                    CoachAssignment.status == CoachAssignmentStatus.ACTIVE,
                )
                .limit(1)
            )
        if assignment is None:
            raise HTTPException(
                status_code=403,
                detail={"error": "Forbidden", "message": "Member not assigned to this coach"},
            )

        return user

    return _assigned_coach_dependency
