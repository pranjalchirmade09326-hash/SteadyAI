from __future__ import annotations

import logging
import re
import uuid
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security as core_security
from app.core.config import Settings
from app.core.deps import resolve_user_workspace
from app.core.errors import AppError
from app.models.enums import UserRole
from app.models.user import User, Workspace, WorkspaceMember
from app.schemas.auth import (
    AuthMeResponse,
    AuthMeUserPayload,
    AuthTokenResponse,
    AuthUserPayload,
    GoogleCallbackRequest,
    GoogleCallbackResponse,
    LoginRequest,
    RegisterRequest,
)

logger = logging.getLogger(__name__)

GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_TOKENINFO_ENDPOINT = "https://oauth2.googleapis.com/tokeninfo"


async def _build_unique_username(db: AsyncSession, normalized_email: str) -> str:
    local_part = normalized_email.split("@")[0]
    base_username = re.sub(r"[^a-z0-9_]", "_", local_part) or "user"
    existing = await db.scalar(select(User.id).where(User.username == base_username).limit(1))
    if existing is None:
        return base_username
    return f"{base_username}_{str(uuid.uuid4())[:6]}"


async def _create_user_with_workspace(
    db: AsyncSession,
    *,
    normalized_email: str,
    display_name: str,
    password_hash: str | None,
    onboarding_completed: bool,
) -> tuple[User, Workspace, WorkspaceMember]:
    username = await _build_unique_username(db, normalized_email)
    user = User(
        email=normalized_email,
        username=username,
        display_name=display_name,
        password_hash=password_hash,
        role=UserRole.MEMBER,
        onboarding_completed=onboarding_completed,
    )
    db.add(user)
    await db.flush()

    workspace = Workspace(
        id=str(uuid.uuid4()),
        name=f"{user.display_name or 'User'}'s Personal Space",
        owner_id=user.id,
    )
    db.add(workspace)
    await db.flush()

    membership = WorkspaceMember(
        id=str(uuid.uuid4()),
        user_id=user.id,
        workspace_id=workspace.id,
        role=UserRole.MEMBER,
    )
    db.add(membership)
    return user, workspace, membership


async def register_user(db: AsyncSession, payload: RegisterRequest, settings: Settings) -> AuthTokenResponse:
    """Register a new MEMBER user and personal workspace in a single transaction."""
    if not isinstance(payload.email, str) or not payload.email.strip():
        raise AppError(400, "Email is required", "Email is required")

    if not isinstance(payload.password, str) or len(payload.password) < 8:
        raise AppError(
            400,
            "Password must be at least 8 characters long",
            "Password must be at least 8 characters long",
        )

    normalized_email = payload.email.strip().lower()
    existing = await db.scalar(select(User.id).where(func.lower(User.email) == normalized_email).limit(1))
    if existing is not None:
        raise AppError(409, "Conflict", "An account with this email already exists")

    local_part = normalized_email.split("@")[0]
    base_username = re.sub(r"[^a-z0-9_]", "_", local_part) or "user"
    display_name = payload.name.strip() if isinstance(payload.name, str) and payload.name.strip() else base_username
    password_hash = core_security.hash_password(payload.password)

    try:
        user, workspace, _ = await _create_user_with_workspace(
            db,
            normalized_email=normalized_email,
            display_name=display_name,
            password_hash=password_hash,
            onboarding_completed=True,
        )
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise AppError(409, "Conflict", "An account with this email already exists") from exc

    token = core_security.sign_jwt(
        str(user.id),
        email=user.email,
        role=UserRole.MEMBER.value,
        workspace_id=workspace.id,
        secret=settings.jwt_secret,
    )
    resolved_name = user.display_name or user.username
    return AuthTokenResponse(
        token=token,
        user=AuthUserPayload(
            id=str(user.id),
            email=user.email,
            name=resolved_name,
            display_name=resolved_name,
            role=UserRole.MEMBER,
        ),
    )


async def login_user(db: AsyncSession, payload: LoginRequest, settings: Settings) -> AuthTokenResponse:
    """Authenticate an existing user with required password and timing-safe dummy scrypt check."""
    if not isinstance(payload.email, str) or not payload.email.strip():
        raise AppError(400, "Email is required", "Email is required")

    if not isinstance(payload.password, str) or not payload.password:
        raise AppError(400, "Password is required", "Password is required")

    normalized_email = payload.email.strip().lower()
    user = await db.scalar(select(User).where(func.lower(User.email) == normalized_email).limit(1))

    if user is not None and user.password_hash:
        valid = core_security.verify_password(payload.password, user.password_hash)
    else:
        core_security.verify_password(payload.password, core_security.DUMMY_PASSWORD_HASH)
        valid = False

    if user is None or not user.password_hash or not valid:
        raise AppError(401, "Unauthorized", "Invalid email or password")

    workspace_id, role_str = await resolve_user_workspace(db, str(user.id))
    resolved_role = UserRole(role_str)
    token = core_security.sign_jwt(
        str(user.id),
        email=user.email,
        role=resolved_role.value,
        workspace_id=workspace_id,
        secret=settings.jwt_secret,
    )
    resolved_name = user.display_name or user.username
    return AuthTokenResponse(
        token=token,
        user=AuthUserPayload(
            id=str(user.id),
            email=user.email,
            name=resolved_name,
            display_name=resolved_name,
            role=resolved_role,
        ),
    )


async def get_current_user_me(db: AsyncSession, user_id: str) -> AuthMeResponse:
    """Load current user profile with active workspace and resolved role."""
    try:
        uid = uuid.UUID(user_id)
    except ValueError as exc:
        raise AppError(404, "User not found", "User not found") from exc

    user = await db.scalar(select(User).where(User.id == uid).limit(1))
    if user is None:
        raise AppError(404, "User not found", "User not found")

    workspace_id, role_str = await resolve_user_workspace(db, str(user.id))
    resolved_name = user.display_name or user.username
    return AuthMeResponse(
        user=AuthMeUserPayload(
            id=str(user.id),
            email=user.email,
            name=resolved_name,
            display_name=resolved_name,
            role=UserRole(role_str),
            workspace_id=workspace_id,
        )
    )


async def _exchange_code_for_id_token(
    client: httpx.AsyncClient,
    *,
    code: str,
    redirect_uri: str,
    google_client_id: str,
    google_client_secret: str,
) -> str:
    try:
        response = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": google_client_id,
                "client_secret": google_client_secret,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            timeout=5.0,
        )
    except httpx.HTTPError as exc:
        logger.warning("Google token exchange request failed: %s", type(exc).__name__)
        raise AppError(401, "Google token exchange failed") from exc

    if response.status_code >= 400:
        logger.warning("Google token exchange returned HTTP %s", response.status_code)
        raise AppError(401, "Google token exchange failed")

    try:
        payload = response.json()
    except ValueError as exc:
        raise AppError(401, "Google token exchange failed: invalid response") from exc

    id_token = payload.get("id_token") if isinstance(payload, dict) else None
    if not isinstance(id_token, str) or not id_token.strip():
        raise AppError(401, "Google token exchange failed: missing id_token")
    return id_token


async def _verify_google_id_token(
    client: httpx.AsyncClient,
    *,
    id_token: str,
    google_client_id: str,
) -> dict[str, Any]:
    try:
        response = await client.get(
            GOOGLE_TOKENINFO_ENDPOINT,
            params={"id_token": id_token},
            timeout=5.0,
        )
    except httpx.HTTPError as exc:
        raise AppError(401, "Google ID token verification failed") from exc

    if response.status_code >= 400:
        raise AppError(401, "Google ID token verification failed")

    try:
        payload = response.json()
    except ValueError as exc:
        raise AppError(401, "Google ID token verification failed") from exc

    if not isinstance(payload, dict):
        raise AppError(401, "Google ID token verification failed")

    if payload.get("error_description"):
        raise AppError(401, f"Google token invalid: {payload['error_description']}")

    if payload.get("aud") != google_client_id:
        raise AppError(401, "Google ID token audience mismatch")

    email_verified = payload.get("email_verified")
    if not (email_verified is True or email_verified == "true"):
        raise AppError(401, "Google account email is not verified")

    sub = payload.get("sub")
    email = payload.get("email")
    if not isinstance(sub, str) or not sub.strip() or not isinstance(email, str) or not email.strip():
        raise AppError(401, "Google ID token missing required fields")

    return payload


async def google_oauth_callback(
    db: AsyncSession,
    payload: GoogleCallbackRequest,
    settings: Settings,
    http_client: httpx.AsyncClient | None,
) -> GoogleCallbackResponse:
    """Authenticate or provision user + personal workspace via Google code or idToken."""
    has_id_token = isinstance(payload.id_token, str) and bool(payload.id_token.strip())
    has_code = (
        isinstance(payload.code, str)
        and bool(payload.code.strip())
        and isinstance(payload.redirect_uri, str)
        and bool(payload.redirect_uri.strip())
    )
    if not has_id_token and not has_code:
        raise AppError(400, "Either idToken or code and redirectUri are required")

    if not settings.google_client_id.strip():
        raise AppError(503, "Google OAuth is not configured on the server.")
    if not settings.jwt_secret.strip():
        raise AppError(503, "JWT signing secret is not configured on the server.")

    if not has_id_token and not settings.google_client_secret.strip():
        raise AppError(503, "Google OAuth is not configured on the server.")

    async def _run_google_lookup(client: httpx.AsyncClient) -> dict[str, Any]:
        raw_id_token = payload.id_token.strip() if has_id_token and payload.id_token else ""
        if not has_id_token:
            assert payload.code is not None and payload.redirect_uri is not None
            raw_id_token = await _exchange_code_for_id_token(
                client,
                code=payload.code.strip(),
                redirect_uri=payload.redirect_uri.strip(),
                google_client_id=settings.google_client_id.strip(),
                google_client_secret=settings.google_client_secret.strip(),
            )
        return await _verify_google_id_token(
            client,
            id_token=raw_id_token,
            google_client_id=settings.google_client_id.strip(),
        )

    if http_client is not None:
        google_user = await _run_google_lookup(http_client)
    else:
        async with httpx.AsyncClient(timeout=None) as scoped_client:
            google_user = await _run_google_lookup(scoped_client)

    normalized_email = str(google_user["email"]).strip().lower()
    google_name = google_user.get("name")
    user = await db.scalar(select(User).where(func.lower(User.email) == normalized_email).limit(1))

    if user is None:
        local_part = normalized_email.split("@")[0]
        base_username = re.sub(r"[^a-z0-9_]", "_", local_part) or "user"
        display_name = google_name.strip() if isinstance(google_name, str) and google_name.strip() else base_username
        user, workspace, membership = await _create_user_with_workspace(
            db,
            normalized_email=normalized_email,
            display_name=display_name,
            password_hash=None,
            onboarding_completed=False,
        )
        await db.commit()
        workspace_id = workspace.id
        resolved_role = membership.role.value
    else:
        workspace_id, resolved_role = await resolve_user_workspace(db, str(user.id))

    jwt_token = core_security.sign_jwt(
        str(user.id),
        email=user.email,
        role=resolved_role,
        workspace_id=workspace_id,
        secret=settings.jwt_secret,
    )
    return GoogleCallbackResponse(token=jwt_token, user_id=str(user.id))
