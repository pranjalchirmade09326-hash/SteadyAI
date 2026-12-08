from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, require_assigned_coach, require_role
from app.schemas.coach import (
    CoachFeedbackPostInactivityResponse,
    CoachFeedbackPostRequest,
    CoachFeedbackPostResponse,
    CoachMemberReportsResponse,
    CoachMetricsResponse,
    CoachReviewQueueResponse,
    CoachRosterResponse,
)
from app.services.coach import (
    get_coach_member_reports,
    get_coach_metrics,
    get_coach_review_queue,
    get_coach_roster,
    submit_coach_feedback,
)

router = APIRouter(prefix="/coach", tags=["coach"])


@router.get("/roster", response_model=CoachRosterResponse, response_model_by_alias=True)
async def coach_roster_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(require_role("COACH"))],
) -> CoachRosterResponse:
    return await get_coach_roster(session, coach_id=uuid.UUID(current_user.user_id))


@router.get("/review-queue", response_model=CoachReviewQueueResponse, response_model_by_alias=True)
async def coach_review_queue_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(require_role("COACH"))],
) -> CoachReviewQueueResponse:
    return await get_coach_review_queue(session, coach_id=uuid.UUID(current_user.user_id))


@router.get("/feedback-queue", response_model=CoachReviewQueueResponse, response_model_by_alias=True)
async def coach_feedback_queue_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(require_role("COACH"))],
) -> CoachReviewQueueResponse:
    return await get_coach_review_queue(session, coach_id=uuid.UUID(current_user.user_id))


@router.post(
    "/feedback",
    response_model=CoachFeedbackPostResponse | CoachFeedbackPostInactivityResponse,
    response_model_by_alias=True,
)
async def coach_feedback_post_route(
    payload: CoachFeedbackPostRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(require_role("COACH"))],
) -> CoachFeedbackPostResponse | CoachFeedbackPostInactivityResponse:
    return await submit_coach_feedback(
        session,
        coach_id=uuid.UUID(current_user.user_id),
        caller_role=current_user.role or "COACH",
        payload=payload,
    )


@router.get("/metrics", response_model=CoachMetricsResponse, response_model_by_alias=True)
async def coach_metrics_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(require_role("COACH"))],
) -> CoachMetricsResponse:
    return await get_coach_metrics(session, coach_id=uuid.UUID(current_user.user_id))


@router.get("/members/{id}/reports", response_model=CoachMemberReportsResponse, response_model_by_alias=True)
async def coach_member_reports_route(
    id: str,
    session: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[CurrentUser, Depends(require_assigned_coach("id"))],
    limit: int | None = None,
    from_date: Annotated[str | None, Query(alias="from")] = None,
) -> CoachMemberReportsResponse:
    return await get_coach_member_reports(
        session,
        member_id=id,
        limit=limit,
        from_date=from_date,
    )
