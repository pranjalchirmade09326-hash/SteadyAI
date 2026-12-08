from __future__ import annotations

from pydantic import Field

from app.schemas.common import CamelModel, JsDatetime, JsNumber


class ReportPeriodSchema(CamelModel):
    days: int
    period_from: JsDatetime = Field(serialization_alias="from")
    to: JsDatetime


class ReportChallengeSchema(CamelModel):
    active_participation: bool
    total_check_ins: int
    completed: int
    partial: int
    skipped: int
    completion_rate: int | float
    current_streak_days: int


class ReportNutritionSchema(CamelModel):
    entries: int
    calories: int
    protein_g: JsNumber
    carbs_g: JsNumber
    fat_g: JsNumber
    avg_calories_per_entry: int


class ReportFeedbackCountsSchema(CamelModel):
    too_easy: int = Field(serialization_alias="TOO_EASY")
    just_right: int = Field(serialization_alias="JUST_RIGHT")
    too_hard: int = Field(serialization_alias="TOO_HARD")


class ReportWorkoutSchema(CamelModel):
    sessions: int
    total_minutes: int
    avg_minutes_per_session: int
    avg_completion_rate: int | float
    feedback: ReportFeedbackCountsSchema


class ReportPostTypesSchema(CamelModel):
    win: int = Field(serialization_alias="WIN")
    question: int = Field(serialization_alias="QUESTION")
    check_in: int = Field(serialization_alias="CHECK_IN")


class ReportCommunitySchema(CamelModel):
    posts: int
    post_types: ReportPostTypesSchema
    reactions_given: int
    reactions_received: int
    replies_received: int


class ReportTrendPointSchema(CamelModel):
    date: str
    label: str
    value: int


class ReportTrendsSchema(CamelModel):
    days: int
    check_ins_completed: list[ReportTrendPointSchema]
    calories: list[ReportTrendPointSchema]
    workout_minutes: list[ReportTrendPointSchema]
    community_posts: list[ReportTrendPointSchema]


class ReportsOverviewResponse(CamelModel):
    period: ReportPeriodSchema
    challenge: ReportChallengeSchema
    nutrition: ReportNutritionSchema
    workout: ReportWorkoutSchema
    community: ReportCommunitySchema
    trends: ReportTrendsSchema
