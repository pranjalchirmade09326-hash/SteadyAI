from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.schemas.member import (
    LogWaterRequest,
    LogWaterResponse,
    MemberCoachFeedbackResponse,
    MemberDashboardResponse,
)
from app.services.member import (
    get_member_coach_feedback,
    get_member_dashboard,
    log_member_water,
)

router = APIRouter(prefix="/member", tags=["member"])


@router.get("/dashboard", response_model=MemberDashboardResponse, response_model_by_alias=True)
async def member_dashboard_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> MemberDashboardResponse:
    return await get_member_dashboard(session, uuid.UUID(current_user.user_id))


@router.post("/water", status_code=201, response_model=LogWaterResponse, response_model_by_alias=True)
async def member_water_route(
    body: LogWaterRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> LogWaterResponse:
    return await log_member_water(
        session,
        user_id=uuid.UUID(current_user.user_id),
        raw_amount_ml=body.amount_ml,
    )


@router.get("/coach-feedback", response_model=MemberCoachFeedbackResponse, response_model_by_alias=True)
async def member_coach_feedback_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> MemberCoachFeedbackResponse:
    return await get_member_coach_feedback(session, uuid.UUID(current_user.user_id))
