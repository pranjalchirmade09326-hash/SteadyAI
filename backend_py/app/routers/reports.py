from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.schemas.reports import ReportsOverviewResponse
from app.services.reports import get_reports_overview

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/overview", response_model=ReportsOverviewResponse, response_model_by_alias=True)
async def reports_overview_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    days: int = 7,
) -> ReportsOverviewResponse:
    return await get_reports_overview(
        session,
        user_id=uuid.UUID(current_user.user_id),
        days=days,
    )
