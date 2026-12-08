from __future__ import annotations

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
    calorie_adjustment_kcal: int | None = None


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

