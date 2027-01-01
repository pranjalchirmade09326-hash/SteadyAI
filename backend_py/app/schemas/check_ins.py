from __future__ import annotations

import uuid
from typing import Any

from app.models.enums import DailyParticipationStatus
from app.schemas.common import CamelModel, JsDatetime

VALID_MOODS: frozenset[str] = frozenset({"HAPPY", "ENERGETIC", "NEUTRAL", "STRESSED", "TIRED", "LOW"})
VALID_CONSISTENCY_STATUSES: frozenset[str] = frozenset(
    {
        DailyParticipationStatus.COMPLETED.value,
        DailyParticipationStatus.PARTIAL.value,
        DailyParticipationStatus.SKIPPED.value,
    }
)
HABIT_KEYS: tuple[str, ...] = (
    "physicalActivity",
    "healthyEating",
    "sleepQuality",
    "mindfulness",
)


class CheckInConsistencyMetric(CamelModel):
    check_ins: int
    days: int
    percentage: int


class DailyCheckInListItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    check_in_date: JsDatetime
    entry_date: str
    mood: str
    habits: dict[str, Any] | list[Any]
    water_intake_ml: int
    physical_activity: bool
    healthy_eating: bool
    sleep_quality: bool
    mindfulness: bool
    consistency: DailyParticipationStatus
    reflection: str | None
    reflection_prompt: str | None
    reflection_text: str | None
    encouragement: str | None
    created_at: JsDatetime
    updated_at: JsDatetime


class DailyCheckInCreatedItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    check_in_date: JsDatetime
    entry_date: JsDatetime
    mood: str
    habits: dict[str, Any] | list[Any]
    water_intake_ml: int
    physical_activity: bool
    healthy_eating: bool
    sleep_quality: bool
    mindfulness: bool
    consistency: DailyParticipationStatus
    reflection: str | None
    reflection_prompt: str | None
    reflection_text: str | None
    encouragement: str | None
    created_at: JsDatetime
    updated_at: JsDatetime


class DailyCheckInListResponse(CamelModel):
    items: list[DailyCheckInListItemSchema]
    today: str
    weekly: CheckInConsistencyMetric
    monthly: CheckInConsistencyMetric


class DailyCheckInCreateResponse(CamelModel):
    item: DailyCheckInCreatedItemSchema
