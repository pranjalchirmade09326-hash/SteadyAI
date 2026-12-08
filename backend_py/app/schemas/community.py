from __future__ import annotations

import uuid

from pydantic import ConfigDict, Field
from pydantic.alias_generators import to_camel

from app.models.enums import PostType, ReactionType
from app.schemas.common import CamelModel, JsDatetime


class PostAuthorSchema(CamelModel):
    id: uuid.UUID
    username: str
    display_name: str | None


class PostGroupSchema(CamelModel):
    id: uuid.UUID
    name: str


class PostChallengeSchema(CamelModel):
    id: uuid.UUID
    title: str


class ReactionSchema(CamelModel):
    id: uuid.UUID
    type: ReactionType
    user_id: uuid.UUID
    created_at: JsDatetime


class PostResponse(CamelModel):
    id: uuid.UUID
    author_id: uuid.UUID
    group_id: uuid.UUID
    challenge_id: uuid.UUID | None
    parent_post_id: uuid.UUID | None
    type: PostType
    content: str
    created_at: JsDatetime
    updated_at: JsDatetime
    author: PostAuthorSchema
    group: PostGroupSchema | None
    challenge: PostChallengeSchema | None
    reactions: list[ReactionSchema]


class FeedCursorSchema(CamelModel):
    created_at: JsDatetime
    id: uuid.UUID


class CommunityFeedResponse(CamelModel):
    group_id: uuid.UUID | None
    active_challenge_id: uuid.UUID | None
    items: list[PostResponse]
    next_cursor: FeedCursorSchema | None


class CreatePostRequest(CamelModel):
    type: str
    content: str


class CreateReactionRequest(CamelModel):
    type: str | None = None


class DailySummaryRequest(CamelModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        extra="ignore",
    )

    since_hours: float | None = None


class SummaryWindowSchema(CamelModel):
    window_from: JsDatetime = Field(serialization_alias="from")
    to: JsDatetime
    hours: int


class SummaryScopeSchema(CamelModel):
    group_id: uuid.UUID | None
    active_challenge_id: uuid.UUID | None


class SummaryTotalsSchema(CamelModel):
    posts: int
    reactions: int
    unique_authors: int


class SummaryHighlightSchema(CamelModel):
    id: uuid.UUID
    author: str
    created_at: JsDatetime
    reactions: int
    content: str


class SummaryWinsSchema(CamelModel):
    count: int
    highlights: list[SummaryHighlightSchema]


class SummaryQuestionsSchema(CamelModel):
    count: int
    unanswered_count: int
    open_questions: list[SummaryHighlightSchema]


class KeywordCountSchema(CamelModel):
    keyword: str
    count: int


class PostTypeCountSchema(CamelModel):
    type: str
    count: int


class SummaryTrendsSchema(CamelModel):
    top_keywords: list[KeywordCountSchema]
    post_types: list[PostTypeCountSchema]


class ActiveAuthorStatSchema(CamelModel):
    author_id: uuid.UUID
    author: str
    posts: int
    reactions_received: int


class SummaryEngagementSchema(CamelModel):
    average_reactions_per_post: int | float
    most_active_authors: list[ActiveAuthorStatSchema]


class CommunityDailySummaryDetailSchema(CamelModel):
    generated_at: JsDatetime
    window: SummaryWindowSchema
    scope: SummaryScopeSchema
    totals: SummaryTotalsSchema
    wins: SummaryWinsSchema
    questions: SummaryQuestionsSchema
    trends: SummaryTrendsSchema
    engagement: SummaryEngagementSchema


class CommunityDailySummaryResponse(CamelModel):
    summary: CommunityDailySummaryDetailSchema
    saved_path: str | None
