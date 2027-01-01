from __future__ import annotations

import uuid
from typing import Literal

from pydantic import ConfigDict
from pydantic.alias_generators import to_camel

from app.models.enums import AssistantMessageRole
from app.schemas.common import CamelModel, JsDatetime, JsNumber

AssistantIntent = Literal[
    "FITNESS",
    "NUTRITION",
    "TRACKING",
    "CHECK_IN",
    "COMMUNITY",
    "REPORTS",
    "STORE",
    "EDUCATION",
    "GENERAL",
]

AssistantRoutedTo = Literal[
    "WORKOUT_COACH",
    "EDUCATOR",
    "MEAL_PLANNER",
    "HABIT_COACH",
    "COMMUNITY_GUIDE",
    "NUTRITION_LOG",
    "CLINICAL_SAFETY",
]


class AssistantMessageRequest(CamelModel):
    """Loose validation envelope matching Node POST /api/assistant/message checks."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    message: str | None = None
    conversation_id: str | None = None


class AssistantCardAction(CamelModel):
    label: str
    prompt: str


class AssistantCard(CamelModel):
    id: str
    type: Literal["summary", "reasoning", "next_steps"]
    title: str
    body: str | None = None
    items: list[str] | None = None
    actions: list[AssistantCardAction] | None = None


class AssistantWorkoutExercise(CamelModel):
    name: str
    duration_min: int
    reps: str
    note: str
    thumbnail_label: str | None = None
    media_url: str | None = None
    media_type: str | None = None
    gif_url: str | None = None
    video_url: str | None = None
    demo_url: str | None = None
    embed_url: str | None = None
    video_id: str | None = None


class AssistantWorkoutPlan(CamelModel):
    plan_id: str
    title: str
    focus: str
    estimated_total_min: int
    exercises: list[AssistantWorkoutExercise]


class AssistantMealOption(CamelModel):
    name: str
    image_url: str
    calories: int
    protein_g: JsNumber
    prep_time_min: int
    tags: list[str]
    ingredients: list[str]
    steps: list[str]
    note: str
    youtube_search_query: str | None = None
    video_urls: list[str] | None = None


class AssistantMealPlan(CamelModel):
    plan_id: str
    title: str
    goal: str
    options: list[AssistantMealOption]


class AssistantNutritionTotals(CamelModel):
    calories: int
    protein_g: JsNumber
    carbs_g: JsNumber
    fat_g: JsNumber


class AssistantNutritionTodaySummary(CamelModel):
    calories: int
    protein_g: JsNumber
    carbs_g: JsNumber
    fat_g: JsNumber
    entries: int


class AssistantNutritionLog(CamelModel):
    entry_id: str
    meal_text: str
    consumed_at: JsDatetime
    totals: AssistantNutritionTotals
    today_summary: AssistantNutritionTodaySummary


class AssistantMessageResponse(CamelModel):
    reply: str
    conversation_id: str
    disclaimer: str
    routed_to: AssistantRoutedTo
    intent: AssistantIntent
    tool_invocations: list[str]
    agent_run_id: str | None = None
    workout_plan: AssistantWorkoutPlan | None = None
    meal_plan: AssistantMealPlan | None = None
    nutrition_log: AssistantNutritionLog | None = None
    cards: list[AssistantCard]
    persistence_warning: str | None = None


class AssistantHistoryMessage(CamelModel):
    id: uuid.UUID
    role: AssistantMessageRole
    content: str
    created_at: JsDatetime


class AssistantHistoryConversation(CamelModel):
    id: uuid.UUID
    title: str
    messages: list[AssistantHistoryMessage]


class AssistantHistoryResponse(CamelModel):
    conversation: AssistantHistoryConversation | None


class AssistantConversationSummary(CamelModel):
    id: uuid.UUID
    title: str
    updated_at: JsDatetime
    preview: str


class AssistantConversationsResponse(CamelModel):
    conversations: list[AssistantConversationSummary]
