from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Body, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings
from app.schemas.user_api_keys import ApiKeysStatusResponse, SaveApiKeysRequest, SaveApiKeysResponse
from app.services.user_api_keys import get_user_api_keys_status, save_user_api_keys

router = APIRouter(tags=["user-api-keys"])


@router.get(
    "/user/api-keys",
    status_code=200,
    response_model=ApiKeysStatusResponse,
    response_model_by_alias=True,
)
async def get_api_keys(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> ApiKeysStatusResponse:
    """Return masked status of authenticated user's stored Gemini and Groq API keys."""
    return await get_user_api_keys_status(db, user_id=current_user.user_id, settings=settings)


@router.post(
    "/user/api-keys",
    status_code=200,
    response_model=SaveApiKeysResponse,
    response_model_by_alias=True,
)
async def post_api_keys(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    payload: Annotated[SaveApiKeysRequest | None, Body()] = None,
) -> SaveApiKeysResponse:
    """Encrypt with Fernet and upsert or clear the user's Gemini and Groq API keys."""
    resolved_payload = payload if payload is not None else SaveApiKeysRequest()
    return await save_user_api_keys(db, user_id=current_user.user_id, payload=resolved_payload, settings=settings)
