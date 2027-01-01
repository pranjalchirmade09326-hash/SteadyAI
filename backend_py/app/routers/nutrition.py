from __future__ import annotations

import uuid
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, get_app_settings
from app.schemas.nutrition import (
    IngestNutritionRequest,
    IngestNutritionResponse,
    NutritionEntryDetailResponse,
    NutritionGoalDefaultResponse,
    NutritionGoalResponse,
    NutritionImageResponse,
    TodayNutritionResponse,
    UpsertNutritionGoalRequest,
)
from app.services.nutrition import (
    MAX_UPLOAD_IMAGE_BYTES,
    add_nutrition_image_to_entry,
    get_nutrition_goals,
    get_today_nutrition,
    ingest_nutrition_entry,
    list_recent_nutrition_entries,
    upsert_nutrition_goals,
)

router = APIRouter(prefix="/nutrition", tags=["nutrition"])


def _get_http_client(request: Request) -> httpx.AsyncClient | None:
    client = getattr(getattr(request.app, "state", None), "http_client", None)
    return client if isinstance(client, httpx.AsyncClient) else None


@router.post("/ingest", status_code=201, response_model=IngestNutritionResponse, response_model_by_alias=True)
async def ingest_nutrition_route(
    request: Request,
    body: IngestNutritionRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> IngestNutritionResponse:
    return await ingest_nutrition_entry(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
        settings=get_app_settings(request),
        http_client=_get_http_client(request),
    )


@router.post("/{entry_id}/images", status_code=201, response_model=NutritionImageResponse, response_model_by_alias=True)
async def upload_nutrition_image_route(
    entry_id: str,
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    file: Annotated[UploadFile, File(...)],
) -> NutritionImageResponse:
    file_bytes = await file.read(MAX_UPLOAD_IMAGE_BYTES + 1)
    return await add_nutrition_image_to_entry(
        session,
        user_id=uuid.UUID(current_user.user_id),
        entry_id=entry_id,
        content=file_bytes,
        mime_type=file.content_type or "",
        settings=get_app_settings(request),
        http_client=_get_http_client(request),
    )


@router.get("/today", response_model=TodayNutritionResponse, response_model_by_alias=True)
async def get_nutrition_today_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> TodayNutritionResponse:
    return await get_today_nutrition(session, user_id=uuid.UUID(current_user.user_id))


@router.get("/entries", response_model=list[NutritionEntryDetailResponse], response_model_by_alias=True)
async def list_nutrition_entries_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    limit: int = 10,
) -> list[NutritionEntryDetailResponse]:
    return await list_recent_nutrition_entries(
        session,
        user_id=uuid.UUID(current_user.user_id),
        limit=limit,
    )


@router.get(
    "/goals",
    response_model=NutritionGoalResponse | NutritionGoalDefaultResponse,
    response_model_by_alias=True,
)
async def get_nutrition_goals_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> NutritionGoalResponse | NutritionGoalDefaultResponse:
    return await get_nutrition_goals(session, user_id=uuid.UUID(current_user.user_id))


@router.post("/goals", response_model=NutritionGoalResponse, response_model_by_alias=True)
async def upsert_nutrition_goals_route(
    body: UpsertNutritionGoalRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> NutritionGoalResponse:
    return await upsert_nutrition_goals(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
    )
