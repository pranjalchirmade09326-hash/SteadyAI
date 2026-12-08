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
