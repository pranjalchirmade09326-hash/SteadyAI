from __future__ import annotations

import uuid
from typing import Any

from app.models.enums import (
    CoachFeedbackStatus,
    HealthRecordType,
    NotificationDeliveryStatus,
    NotificationType,
)
from app.schemas.common import CamelModel, JsDatetime, JsNumber


class ProgressSummarySchema(CamelModel):
    current_streak_days: int
    completion_rate: int | float
    total_check_ins: int


class DailyTaskSchema(CamelModel):
    id: str
    title: str
    completed: bool


class RecentActivitySchema(CamelModel):
    id: str
    type: str
    description: str
    timestamp: JsDatetime


class DashboardCoachFeedbackSchema(CamelModel):
    id: str
    topic: str
    coach_reply: str
    responded_at: JsDatetime


class HealthRecordHistoryItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    connection_id: uuid.UUID
    sync_batch_id: uuid.UUID | None
    external_record_id: str
    type: HealthRecordType
    start_time: JsDatetime
    end_time: JsDatetime | None
    value: JsNumber | None
    unit: str | None
    source_app: str | None
    metadata: dict[str, Any] | list[Any] | None
    source_updated_at: JsDatetime | None
    created_at: JsDatetime
    updated_at: JsDatetime


class DashboardWorkoutsSchema(CamelModel):
    sessions: int
    total_minutes: int
    history: list[HealthRecordHistoryItemSchema]


class DashboardNutritionSchema(CamelModel):
    calories: int
    target_calories: int
    protein_g: JsNumber
    target_protein_g: JsNumber
    carbs_g: JsNumber
    target_carbs_g: JsNumber
    fat_g: JsNumber
    target_fat_g: JsNumber
    water_ml: int
    target_water_ml: int
    entries: int


class CheckInStatusSchema(CamelModel):
    today_status: str
    latest_check_in_date: JsDatetime | None


class MemberDashboardResponse(CamelModel):
    progress_summary: ProgressSummarySchema
    daily_tasks: list[DailyTaskSchema]
    recent_activity: list[RecentActivitySchema]
    coach_feedback: list[DashboardCoachFeedbackSchema]
    workouts: DashboardWorkoutsSchema
    nutrition: DashboardNutritionSchema
    check_in_status: CheckInStatusSchema


class LogWaterRequest(CamelModel):
    amount_ml: float


class WaterLogEntrySchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    amount_ml: int
    logged_at: JsDatetime
    created_at: JsDatetime
    updated_at: JsDatetime


class LogWaterResponse(CamelModel):
    success: bool
    logged: WaterLogEntrySchema
    amount_added_ml: int
    total_today_water_ml: int


class CoachFeedbackItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    product_id: uuid.UUID
    purchase_id: uuid.UUID | None
    topic: str
    context: str | None
    preferred_outcome: str | None
    status: CoachFeedbackStatus
    coach_reply: str | None
    responded_at: JsDatetime | None
    created_at: JsDatetime
    updated_at: JsDatetime


class CoachNotificationItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    type: NotificationType
    status: NotificationDeliveryStatus
    channel: str
    scheduled_at_utc: JsDatetime
    dispatched_at_utc: JsDatetime
    dedupe_key: str | None
    payload: dict[str, Any] | list[Any] | None
    reason: str | None
    created_at: JsDatetime
    updated_at: JsDatetime


class MemberCoachFeedbackResponse(CamelModel):
    total: int
    feedback: list[CoachFeedbackItemSchema]
    notifications: list[CoachNotificationItemSchema]
