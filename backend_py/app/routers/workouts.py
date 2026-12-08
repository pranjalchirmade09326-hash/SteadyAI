from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, authenticate
from app.core.errors import AppError
from app.schemas.workouts import (
    ExerciseMediaResponse,
    TodayWorkoutsResponse,
    UpdateWorkoutPreferencesRequest,
    WorkoutDedupLogResponse,
    WorkoutHistoryResponse,
    WorkoutLogResponse,
    WorkoutPreferencesResponse,
    WorkoutSessionSummaryRequest,
)
from app.services.workouts import (
    get_today_workouts,
    get_workout_history_summary,
    get_workout_preferences,
    list_exercise_media_catalog,
    log_workout_session_summary,
    update_workout_preferences,
)

router = APIRouter(prefix="/workouts", tags=["workouts"])


@router.get("/preferences", response_model=WorkoutPreferencesResponse, response_model_by_alias=True)
async def get_preferences_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> WorkoutPreferencesResponse:
    return await get_workout_preferences(session, uuid.UUID(current_user.user_id))


@router.post("/preferences", response_model=WorkoutPreferencesResponse, response_model_by_alias=True)
async def update_preferences_route(
    body: UpdateWorkoutPreferencesRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> WorkoutPreferencesResponse:
    return await update_workout_preferences(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
    )


@router.get("/today", response_model=TodayWorkoutsResponse, response_model_by_alias=True)
async def get_today_workouts_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> TodayWorkoutsResponse:
    return await get_today_workouts(session, uuid.UUID(current_user.user_id))


@router.get("/history", response_model=WorkoutHistoryResponse, response_model_by_alias=True)
async def get_workout_history_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
    window_days: Annotated[int, Query(alias="windowDays")] = 30,
) -> WorkoutHistoryResponse:
    return await get_workout_history_summary(
        session,
        uuid.UUID(current_user.user_id),
        window_days=window_days,
    )


@router.get("/exercise-media", response_model=list[ExerciseMediaResponse], response_model_by_alias=True)
async def list_exercise_media_route(
    session: Annotated[AsyncSession, Depends(get_db)],
    _current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> list[ExerciseMediaResponse]:
    return await list_exercise_media_catalog(session)


@router.post(
    "",
    response_model=WorkoutDedupLogResponse | WorkoutLogResponse,
    response_model_by_alias=True,
)
async def log_workout_route(
    body: WorkoutSessionSummaryRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> WorkoutDedupLogResponse | WorkoutLogResponse:
    if body.user_id is not None and body.user_id != current_user.user_id:
        raise AppError(403, "Forbidden", "Cannot log workout for another user")
    return await log_workout_session_summary(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
        default_source_app="steadyai-workout-api",
    )


@router.post(
    "/session-summary",
    response_model=WorkoutDedupLogResponse | WorkoutLogResponse,
    response_model_by_alias=True,
)
async def log_workout_session_summary_route(
    body: WorkoutSessionSummaryRequest,
    session: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[CurrentUser, Depends(authenticate)],
) -> WorkoutDedupLogResponse | WorkoutLogResponse:
    # Deprecated endpoint ignores body userId and derives user solely from JWT.
    return await log_workout_session_summary(
        session,
        user_id=uuid.UUID(current_user.user_id),
        payload=body,
    )
