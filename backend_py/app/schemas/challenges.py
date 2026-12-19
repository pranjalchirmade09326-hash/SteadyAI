from __future__ import annotations

import uuid
from typing import Any

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.models.enums import ChallengeStatus, DailyParticipationStatus, ParticipationStatus
from app.schemas.common import CamelModel, JsDatetime


class ChallengeGroupSchema(CamelModel):
    id: uuid.UUID
    name: str
    description: str | None
    owner_id: uuid.UUID
    created_at: JsDatetime
    updated_at: JsDatetime


class ChallengeCreatorSchema(CamelModel):
    id: uuid.UUID
    username: str
    display_name: str | None


class ChallengeParticipationCheckInSchema(CamelModel):
    check_in_date: JsDatetime
    participation_status: DailyParticipationStatus


class ChallengeParticipationStatusSchema(CamelModel):
    status: ParticipationStatus
    created_at: JsDatetime
    check_ins: list[ChallengeParticipationCheckInSchema]


class ChallengeCountSchema(CamelModel):
    participations: int


class ChallengePublicResponse(CamelModel):
    id: uuid.UUID
    group_id: uuid.UUID
    creator_id: uuid.UUID
    title: str
    description: str | None
    daily_task_description: str | None
    starts_at: JsDatetime | None
    ends_at: JsDatetime | None
    status: ChallengeStatus
    category: str
    difficulty: str
    duration_days: int
    reward: str
    daily_tasks: dict[str, Any] | list[Any] | None
    reward_badge: str | None
    reward_points: int
    image_url: str | None
    created_at: JsDatetime
    updated_at: JsDatetime
    group: ChallengeGroupSchema
    creator: ChallengeCreatorSchema
    count: ChallengeCountSchema = Field(alias="_count", serialization_alias="_count")


class ChallengeAuthResponse(ChallengePublicResponse):
    participations: list[ChallengeParticipationStatusSchema]


class CreateCheckInRequest(CamelModel):
    status: str
    challenge_id: str | None = None


class LatestCheckInSchema(CamelModel):
    date: JsDatetime
    status: DailyParticipationStatus


class CheckInCountsSchema(CamelModel):
    total: int
    completed: int
    partial: int
    skipped: int


class CheckInResponse(CamelModel):
    participation_id: uuid.UUID
    challenge_id: uuid.UUID
    participation_status: ParticipationStatus
    latest_check_in: LatestCheckInSchema | None
    counts: CheckInCountsSchema


class EnrollChallengeRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    user_id: str | None = None


class ParticipationDetailSchema(CamelModel):
    id: uuid.UUID
    status: ParticipationStatus
    created_at: JsDatetime
    updated_at: JsDatetime


class EnrollChallengeResponse(CamelModel):
    user_id: uuid.UUID
    enrolled: bool
    challenge_id: uuid.UUID
    group_id: uuid.UUID
    participation: ParticipationDetailSchema


class WeeklyReflectionRequest(CamelModel):
    challenge_id: str | None = None
    week_label: str | None = None
    total_check_ins: int | float
    completed_count: int | float
    partial_count: int | float
    skipped_count: int | float


class WeeklyReflectionMetricsSchema(CamelModel):
    total_check_ins: int
    completed_count: int
    partial_count: int
    skipped_count: int
    completion_rate: int | float


class WeeklyReflectionResponse(CamelModel):
    challenge_id: str | None
    week_label: str
    metrics: WeeklyReflectionMetricsSchema
    insights: list[str]
    suggestion: str


class JoinParticipationSchema(CamelModel):
    id: uuid.UUID
    challenge_id: uuid.UUID
    user_id: uuid.UUID
    status: ParticipationStatus
    created_at: JsDatetime
    updated_at: JsDatetime


class JoinChallengeResponse(CamelModel):
    participation: JoinParticipationSchema
