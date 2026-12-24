from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.core.errors import parse_json_body_strict
from app.schemas.notifications import NotificationsInboxResponse
from app.services.notifications import (
    handle_reply_notification_event,
    list_user_notifications,
    schedule_daily_check_in,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get(
    "",
    response_model=NotificationsInboxResponse,
    response_model_by_alias=True,
)
async def list_notifications_route(
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> NotificationsInboxResponse:
    """Return the caller's latest 30 in-app notification dispatch log entries."""
    return await list_user_notifications(db, user_id=current_user.user_id)


@router.post("/daily-check-in/schedule")
async def schedule_daily_check_in_route(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    """Upsert notification preferences/schedule and optionally dispatch immediately."""
    raw_body = await parse_json_body_strict(request)
    payload = await schedule_daily_check_in(
        db,
        authenticated_user_id=current_user.user_id,
        raw_body=raw_body,
    )
    return JSONResponse(status_code=200, content=payload)


@router.post("/replies/event")
async def reply_notification_event_route(
    request: Request,
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> JSONResponse:
    """Process a community reply notification event honoring opt-in, cooldown, and 3/hr cap."""
    raw_body = await parse_json_body_strict(request)
    payload = await handle_reply_notification_event(
        db,
        authenticated_user_id=current_user.user_id,
        raw_body=raw_body,
    )
    return JSONResponse(status_code=200, content=payload)
