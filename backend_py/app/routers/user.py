from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.core.errors import AppError
from app.core.rate_limit import limiter
from app.schemas.user import SimpleMessageResponse, UserSettingsResponse
from app.services.user import (
    change_user_password,
    delete_user_account,
    get_user_settings,
    patch_user_settings,
)

router = APIRouter(prefix="/user", tags=["user"])


@router.get(
    "/settings",
    response_model=UserSettingsResponse,
    response_model_by_alias=True,
)
async def get_settings_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> UserSettingsResponse:
    return await get_user_settings(session, uuid.UUID(current_user.user_id))


@router.patch(
    "/settings",
    response_model=UserSettingsResponse,
    response_model_by_alias=True,
)
async def patch_settings_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> UserSettingsResponse:
    try:
        raw_body: Any = await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise AppError(400, "Settings payload must be an object.") from exc
    return await patch_user_settings(session, uuid.UUID(current_user.user_id), raw_body)


@router.post(
    "/password",
    response_model=SimpleMessageResponse,
    response_model_by_alias=True,
)
@limiter.limit("5/minute")
async def change_password_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> SimpleMessageResponse:
    try:
        raw_body: Any = await request.json()
    except (ValueError, UnicodeDecodeError):
        raw_body = None
    return await change_user_password(session, uuid.UUID(current_user.user_id), raw_body)


@router.post(
    "/account/delete",
    response_model=SimpleMessageResponse,
    response_model_by_alias=True,
)
async def delete_account_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> SimpleMessageResponse:
    try:
        raw_body: Any = await request.json()
    except (ValueError, UnicodeDecodeError):
        raw_body = None
    return await delete_user_account(session, uuid.UUID(current_user.user_id), raw_body)
