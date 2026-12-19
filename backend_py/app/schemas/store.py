from __future__ import annotations

from typing import Any

from pydantic import Field

from app.schemas.common import CamelModel, JsDatetime


class StoreProductSchema(CamelModel):
    id: str
    name: str
    description: str
    price_cents: int
    currency: str = "USD"
    category: str = "HEALTHY_LIFESTYLE"
    image_url: str | None = None
    image_gallery: list[str] = Field(default_factory=list)
    rating: float = 4.8
    review_count: int = 0
    benefits: list[str] = Field(default_factory=list)
    materials: str | None = None
    is_featured: bool = False
    is_new_arrival: bool = False
    who_its_for: str
    who_its_not_for: str


class StoreProductsResponse(CamelModel):
    items: list[StoreProductSchema]


class StoreRecommendationProfileSchema(CamelModel):
    primary_goal: str | None = None
    experience_level: str | None = None
    time_availability: str | None = None
    dietary_preferences: list[str] | None = None


class StoreRecommendationRequest(CamelModel):
    user_id: str | None = None
    profile: dict[str, Any] | None = None


class StoreSuggestionSchema(CamelModel):
    product_id: str
    name: str
    explanation: str
    relevance_score: int


class StoreRecommendationsResponse(CamelModel):
    optional: bool
    should_show_suggestions: bool
    presentation: str
    suggestions: list[StoreSuggestionSchema]
    rationale: str


class CoachFeedbackProductSummarySchema(CamelModel):
    id: str
    name: str


class MyCoachFeedbackRequestSchema(CamelModel):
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
    product: CoachFeedbackProductSummarySchema


class MyCoachFeedbackListResponse(CamelModel):
    items: list[MyCoachFeedbackRequestSchema]


class CreateStoreCoachFeedbackRequest(CamelModel):
    product_id: str | None = None
    topic: str | None = None
    context: str | None = None
    preferred_outcome: str | None = None


class StorePurchaseSummarySchema(CamelModel):
    id: str
    total_cents: int
    purchased_at: JsDatetime


class CreateStoreCoachFeedbackResponse(CamelModel):
    request: MyCoachFeedbackRequestSchema
    purchase: StorePurchaseSummarySchema
    message: str
