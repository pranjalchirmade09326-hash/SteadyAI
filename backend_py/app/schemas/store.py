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


class StoreProductDetailSchema(CamelModel):
    id: str
    name: str
    description: str | None = None
    price_cents: int
    currency: str
    category: str
    image_url: str | None = None
    image_gallery: list[str]
    rating: float
    review_count: int
    benefits: list[str]
    materials: str | None = None
    is_featured: bool
    is_new_arrival: bool


class StoreProductFullSchema(CamelModel):
    id: str
    creator_id: str
    name: str
    description: str | None = None
    price_cents: int
    currency: str
    category: str
    gallery_urls: list[str]
    image_url: str | None = None
    image_gallery: list[str]
    rating: float
    review_count: int
    benefits: list[str]
    materials: str | None = None
    ingredients_or_materials: str | None = None
    short_description: str | None = None
    stock_count: int
    is_featured: bool
    is_new_arrival: bool
    is_popular: bool
    is_recommended: bool
    is_active: bool
    created_at: JsDatetime
    updated_at: JsDatetime


class StoreCartItemSchema(CamelModel):
    id: str
    user_id: str
    product_id: str
    quantity: int
    created_at: JsDatetime
    updated_at: JsDatetime
    product: StoreProductFullSchema


class StoreCartResponse(CamelModel):
    items: list[StoreCartItemSchema]
    subtotal_cents: int
    total_cents: int


class StoreCartItemResponse(CamelModel):
    item: StoreCartItemSchema


class StoreMessageResponse(CamelModel):
    message: str


class WishlistProductSummarySchema(CamelModel):
    id: str
    name: str
    image_url: str | None = None
    price_cents: int
    currency: str


class StoreWishlistItemSchema(CamelModel):
    id: str
    user_id: str
    product_id: str
    created_at: JsDatetime
    product: WishlistProductSummarySchema


class StoreWishlistResponse(CamelModel):
    items: list[StoreWishlistItemSchema]


class StoreWishlistCreatedItemSchema(CamelModel):
    id: str
    product_id: str


class StoreWishlistUpsertResponse(CamelModel):
    item: StoreWishlistCreatedItemSchema


class OrderProductSummarySchema(CamelModel):
    id: str
    name: str
    image_url: str | None = None
    currency: str


class StorePurchaseOrderItemSchema(CamelModel):
    id: str
    order_id: str
    buyer_id: str
    product_id: str
    quantity: int
    total_cents: int
    status: str
    customer_name: str | None = None
    customer_email: str | None = None
    delivery_address: str | None = None
    delivery_city: str | None = None
    delivery_postal_code: str | None = None
    delivery_country: str | None = None
    purchased_at: JsDatetime
    created_at: JsDatetime
    updated_at: JsDatetime
    product: OrderProductSummarySchema


class LegacyOrderItemSchema(CamelModel):
    id: str
    quantity: int
    total_cents: int
    product: OrderProductSummarySchema


class StoreOrderGroupSchema(CamelModel):
    order_id: str
    created_at: JsDatetime
    status: str
    total_cents: int
    items: list[StorePurchaseOrderItemSchema | LegacyOrderItemSchema]


class StoreOrdersListResponse(CamelModel):
    items: list[StoreOrderGroupSchema]


class StoreCheckoutResponse(CamelModel):
    order_id: str
    total_cents: int
    items: list[StorePurchaseOrderItemSchema]
    demo_checkout: bool
    payment_status: str
    message: str
