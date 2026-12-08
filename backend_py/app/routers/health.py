from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate, optional_auth
from app.schemas.common import HealthStatusResponse
from app.schemas.health import (
    ConnectSummaryRequest,
    ConnectSummaryResponse,
    HealthRecordTypesResponse,
    VitalsSummaryResponse,
)
from app.services.health import (
    get_vitals_summary,
    ingest_connect_summary,
    list_health_record_types,
)

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthStatusResponse, response_model_by_alias=True)
async def get_health() -> HealthStatusResponse:
    return HealthStatusResponse(status="ok")


@router.post("/health/connect/summary", response_model=ConnectSummaryResponse, response_model_by_alias=True)
async def post_health_connect_summary(
    body: ConnectSummaryRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> ConnectSummaryResponse:
    return await ingest_connect_summary(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
    )


@router.get("/health/vitals-summary", response_model=VitalsSummaryResponse, response_model_by_alias=True)
async def get_health_vitals_summary(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    days: int = 7,
) -> VitalsSummaryResponse:
    return await get_vitals_summary(
        session,
        user_id=uuid.UUID(current_user.user_id),
        period_days=days,
    )


@router.get(
    "/health/connect/record-types",
    response_model=HealthRecordTypesResponse,
    response_model_by_alias=True,
)
async def get_health_connect_record_types(
    _current_user: Annotated[CurrentUser | None, Depends(optional_auth)],
) -> HealthRecordTypesResponse:
    return list_health_record_types()
