from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.core.errors import AppError
from app.schemas.check_ins import DailyCheckInCreateResponse, DailyCheckInListResponse
from app.services.check_ins import create_daily_check_in, list_daily_check_ins

router = APIRouter(prefix="/check-ins", tags=["check-ins"])


@router.get(
    "",
    response_model=DailyCheckInListResponse,
    response_model_by_alias=True,
)
async def list_check_ins_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> DailyCheckInListResponse:
    qp = request.query_params
    from_raw = qp.get("from")
    to_raw = qp.get("to")
    return await list_daily_check_ins(
        session,
        uuid.UUID(current_user.user_id),
        from_raw=from_raw,
        to_raw=to_raw,
    )


@router.post(
    "",
    status_code=201,
    response_model=DailyCheckInCreateResponse,
    response_model_by_alias=True,
)
async def create_check_in_route(
    request: Request,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> DailyCheckInCreateResponse:
    try:
        raw_body: Any = await request.json()
    except (ValueError, UnicodeDecodeError) as exc:
        raise AppError(
            400,
            "Provide a valid mood, habits, water intake, consistency, and reflection (max 500 characters).",
        ) from exc
    return await create_daily_check_in(session, uuid.UUID(current_user.user_id), raw_body)
