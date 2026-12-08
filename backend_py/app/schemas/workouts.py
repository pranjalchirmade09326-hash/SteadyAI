from __future__ import annotations

import uuid
from typing import Any

from pydantic import ConfigDict, StrictFloat, StrictInt, StrictStr
from pydantic.alias_generators import to_camel

from app.models.enums import ExerciseMediaType
from app.schemas.common import CamelModel, JsDatetime

RpeRatingValue = StrictInt | StrictFloat | StrictStr


class WorkoutPreferencesResponse(CamelModel):
    preferred_duration_minutes: int
    preferred_impact: str
    equipment: str
    auto_post_check_in: bool
    updated_at: JsDatetime | None = None


class UpdateWorkoutPreferencesRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    preferred_duration_minutes: float | None = None
    preferred_impact: str | None = None
    equipment: str | None = None
    auto_post_check_in: bool | None = None


class TodayWorkoutItemSchema(CamelModel):
    id: uuid.UUID
    session_id: str
    title: str
    duration_minutes: int
    completed_exercises: int
    total_exercises: int
    feedback: str | None = None
    rpe_rating: RpeRatingValue | None = None
    started_at: JsDatetime
    completed_at: JsDatetime | None = None


class TodayWorkoutsResponse(CamelModel):
    workouts: list[TodayWorkoutItemSchema]
    total_minutes: int


class WorkoutHistoryResponse(CamelModel):
    window_days: int
    sessions: int
    avg_completion_rate: int | float
    avg_duration_minutes: int | float
    last_feedback: str | None
    streak_days: int


class ExerciseMediaResponse(CamelModel):
    id: uuid.UUID
    normalized_name: str
    display_name: str
    thumbnail_label: str | None
    media_url: str | None
    media_type: ExerciseMediaType
    gif_url: str | None
    video_url: str | None
    demo_url: str | None
    created_at: JsDatetime
    updated_at: JsDatetime


class WorkoutSessionSummaryRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    user_id: str | None = None
    session_id: str | None = None
    total_duration_minutes: float | None = None
    duration_minutes: float | None = None
    completed_exercises: int | None = None
    total_exercises: int | None = None
    feedback: str | None = None
    rpe_rating: RpeRatingValue | None = None
    started_at: str | None = None
    completed_at: str | None = None
    source_app: str | None = None
    device_install_id: str | None = None
    workout_plan: dict[str, Any] | None = None
    exercises: list[dict[str, Any]] | None = None
    notes: str | None = None


class WorkoutLogResponse(CamelModel):
    success: bool
    record_id: uuid.UUID
    connection_id: uuid.UUID
    sync_batch_id: uuid.UUID | None
    saved_at: JsDatetime


class WorkoutDedupLogResponse(WorkoutLogResponse):
    deduplicated: bool
