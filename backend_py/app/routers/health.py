from __future__ import annotations

from fastapi import APIRouter

from app.schemas.common import HealthStatusResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthStatusResponse, response_model_by_alias=True)
async def get_health() -> HealthStatusResponse:
    return HealthStatusResponse(status="ok")
