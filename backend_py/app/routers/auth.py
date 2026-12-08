from __future__ import annotations

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings
from app.core.rate_limit import ip_rate_limit_key, limiter
from app.schemas.auth import (
    AuthMeResponse,
    AuthTokenResponse,
    GoogleCallbackRequest,
    GoogleCallbackResponse,
    LoginRequest,
    RegisterRequest,
)
from app.services.auth import get_current_user_me, google_oauth_callback, login_user, register_user

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/register",
    status_code=201,
    response_model=AuthTokenResponse,
    response_model_by_alias=True,
)
@limiter.limit("10/minute", key_func=ip_rate_limit_key)
async def register(
    request: Request,
    payload: RegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthTokenResponse:
    """Register a new user account with MEMBER role and personal workspace."""
    del request
    return await register_user(db, payload, settings)


@router.post(
    "/auth/login",
    status_code=200,
    response_model=AuthTokenResponse,
    response_model_by_alias=True,
)
@limiter.limit("10/minute", key_func=ip_rate_limit_key)
async def login(
    request: Request,
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> AuthTokenResponse:
    """Authenticate a user with required password and issue a workspace-scoped JWT."""
    del request
    return await login_user(db, payload, settings)


@router.get(
    "/auth/me",
    status_code=200,
    response_model=AuthMeResponse,
    response_model_by_alias=True,
)
async def get_me(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> AuthMeResponse:
    """Return authenticated user profile, workspaceId, and resolved role."""
    return await get_current_user_me(db, current_user.user_id)


@router.post(
    "/auth/google/callback",
    status_code=200,
    response_model=GoogleCallbackResponse,
    response_model_by_alias=True,
)
async def google_callback(
    request: Request,
    payload: GoogleCallbackRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> GoogleCallbackResponse:
    """Handle Google OAuth callback via authorization code exchange or ID token verification."""
    http_client_obj = getattr(request.app.state, "http_client", None)
    http_client = http_client_obj if isinstance(http_client_obj, httpx.AsyncClient) else None
    return await google_oauth_callback(db, payload, settings, http_client)
