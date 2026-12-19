from __future__ import annotations

from typing import Any

from pydantic import Field

from app.schemas.common import CamelModel, JsDatetime


class CoachRosterMemberSchema(CamelModel):
    id: str
    name: str
    email: str
    primary_goal: str | None = None
    current_streak: int
    adherence_rate: int | float
    last_check_in_date: JsDatetime | None = None
    last_check_in_status: str | None = None
    pending_feedback_count: int


class CoachRosterResponse(CamelModel):
    coach_id: str
    members: list[CoachRosterMemberSchema]
    total_assigned: int


class CoachReviewQueueItemSchema(CamelModel):
    id: str
    member_id: str
    member_name: str
    avatar_initials: str
    category: str
    topic: str
    context: str | None = None
    preferred_outcome: str | None = None
    summary: str
    workout_summary: str
    status: str
    submitted_at: JsDatetime
    created_at: JsDatetime


class CoachReviewQueueResponse(CamelModel):
    queue: list[CoachReviewQueueItemSchema]
    total: int


class CoachFeedbackPostRequest(CamelModel):
    feedback_request_id: str | None = None
    member_id: str | None = None
    reply: str | None = None
    feedback_text: str | None = None
    category: str | None = None
    calorie_adjustment_kcal: float | None = None


class UpdatedCoachFeedbackRequestSchema(CamelModel):
    id: str
    user_id: str
    product_id: str
    purchase_id: str | None = None
    topic: str
    context: str | None = None
    preferred_outcome: str | None = None
    status: str
    coach_reply: str | None = None
    responded_at: JsDatetime | None = None
    created_at: JsDatetime
    updated_at: JsDatetime


class CoachFeedbackPostResponse(CamelModel):
    success: bool
    message: str
    updated_request: UpdatedCoachFeedbackRequestSchema
    notification_dispatched: bool


class CoachFeedbackPostInactivityResponse(CamelModel):
    success: bool
    message: str
    notification_dispatched: bool


class CoachMetricsResponse(CamelModel):
    total_clients: int
    active_clients: int
    adherence_rate: int | float
    pending_reviews: int
    new_clients_this_week: int
    ai_risk_alerts: int


class CoachMemberSummarySchema(CamelModel):
    id: str
    name: str
    email: str
    primary_goal: str | None = None


class CoachReportHealthRecordSchema(CamelModel):
    id: str
    user_id: str
    connection_id: str
    sync_batch_id: str | None = None
    external_record_id: str
    type: str
    value: int | float | None = None
    unit: str | None = None
    source_app: str | None = None
    source_updated_at: JsDatetime | None = None
    start_time: JsDatetime
    end_time: JsDatetime | None = None
    metadata: dict[str, Any] | list[Any] | None = None
    created_at: JsDatetime
    updated_at: JsDatetime


class CoachReportWorkoutSchema(CamelModel):
    id: str
    duration_minutes: int
    start_time: JsDatetime
    end_time: JsDatetime | None = None
    metadata: dict[str, Any] | list[Any] | None = None


class CoachReportNutritionSchema(CamelModel):
    id: str
    total_calories: int
    total_protein_g: int | float
    total_carbs_g: int | float
    total_fat_g: int | float
    consumed_at: JsDatetime
    raw_text: str | None = None


class CoachReportCheckInSchema(CamelModel):
    id: str
    challenge_id: str
    participation_id: str
    check_in_date: JsDatetime
    participation_status: str
    created_at: JsDatetime
    updated_at: JsDatetime
    completed_task_ids: list[str] = Field(default_factory=list)
    note: str | None = None


class CoachEngagementSummarySchema(CamelModel):
    streak_days: int
    total_check_ins: int
    adherence_rate: int | float


class CoachMemberReportsResponse(CamelModel):
    member: CoachMemberSummarySchema
    health_records: list[CoachReportHealthRecordSchema]
    workout_history: list[CoachReportWorkoutSchema]
    nutrition_overview: list[CoachReportNutritionSchema]
    check_in_history: list[CoachReportCheckInSchema]
    engagement_summary: CoachEngagementSummarySchema

