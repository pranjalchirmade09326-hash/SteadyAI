from __future__ import annotations

import logging
import os
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import Depends, HTTPException, Request
from jwt import PyJWTError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_session_factory
from app.core.security import verify_jwt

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


def _apply_dev_header_auth(request: Request) -> CurrentUser | None:
    settings = get_settings()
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


async def authenticate(request: Request) -> CurrentUser:
    """Require a valid Bearer JWT or gated dev-header identity."""
    dev_user = _apply_dev_header_auth(request)
    if dev_user is not None:
        return dev_user

    token = _extract_bearer_token(request)
    if token is None:
        raise HTTPException(status_code=401, detail={"error": "Missing Bearer token"})

    try:
        claims = verify_jwt(token)
    except (PyJWTError, ValueError) as exc:
        logger.warning("Auth failed: %s", exc)
        raise HTTPException(status_code=401, detail={"error": "Unauthorized"}) from exc

    return CurrentUser(
        user_id=claims.sub,
        email=claims.email,
        role=claims.role,
        workspace_id=claims.workspace_id,
    )


async def optional_auth(request: Request) -> CurrentUser | None:
    """Resolve authenticated identity when provided; continue as None otherwise."""
    dev_user = _apply_dev_header_auth(request)
    if dev_user is not None:
        return dev_user

    token = _extract_bearer_token(request)
    if token is None:
        return None

    try:
        claims = verify_jwt(token)
    except (PyJWTError, ValueError) as exc:
        logger.warning("Optional auth failed, continuing as unauthenticated: %s", exc)
        return None

    return CurrentUser(
        user_id=claims.sub,
        email=claims.email,
        role=claims.role,
        workspace_id=claims.workspace_id,
    )


async def resolve_user_workspace(session: AsyncSession, user_id: str) -> tuple[str, str]:
    """Resolve user's first workspace membership role, creating a personal workspace if absent."""
    member_row = (
        await session.execute(
            text('SELECT "workspaceId", "role"::text FROM "WorkspaceMember" WHERE "userId" = CAST(:user_id AS uuid) LIMIT 1'),
            {"user_id": user_id},
        )
    ).first()
    if member_row is not None:
        return str(member_row[0]), str(member_row[1])

    user_row = (
        await session.execute(
            text('SELECT "id", "displayName" FROM "User" WHERE "id" = CAST(:user_id AS uuid) LIMIT 1'),
            {"user_id": user_id},
        )
    ).first()
    if user_row is None:
        raise ValueError("User not found for workspace resolution")

    display_name = str(user_row[1]) if user_row[1] else "User"
    workspace_id = str(uuid.uuid4())
    membership_id = str(uuid.uuid4())
    now = datetime.now(UTC).replace(tzinfo=None)

    await session.execute(
        text(
            'INSERT INTO "Workspace" ("id", "name", "ownerId", "createdAt", "updatedAt") '
            'VALUES (:id, :name, CAST(:owner_id AS uuid), :created_at, :updated_at)'
        ),
        {
            "id": workspace_id,
            "name": f"{display_name}'s Personal Space",
            "owner_id": user_id,
            "created_at": now,
            "updated_at": now,
        },
    )
    await session.execute(
        text(
            'INSERT INTO "WorkspaceMember" ("id", "workspaceId", "userId", "role", "createdAt") '
            'VALUES (:id, :workspace_id, CAST(:user_id AS uuid), CAST(:role AS "UserRole"), :created_at)'
        ),
        {
            "id": membership_id,
            "workspace_id": workspace_id,
            "user_id": user_id,
            "role": "MEMBER",
            "created_at": now,
        },
    )
    await session.commit()
    return workspace_id, "MEMBER"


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
