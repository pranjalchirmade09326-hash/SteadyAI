from __future__ import annotations

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.config import Settings
from app.core.errors import AppError
from app.models.enums import CoachFeedbackStatus, PurchaseStatus
from app.models.store import CoachFeedbackRequest, Product, Purchase
from app.schemas.store import (
    CoachFeedbackProductSummarySchema,
    CreateStoreCoachFeedbackRequest,
    CreateStoreCoachFeedbackResponse,
    MyCoachFeedbackListResponse,
    MyCoachFeedbackRequestSchema,
    StoreProductSchema,
    StoreProductsResponse,
    StorePurchaseSummarySchema,
    StoreRecommendationsResponse,
    StoreSuggestionSchema,
)

URGENCY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\blimited time\b", re.IGNORECASE),
    re.compile(r"\bact now\b", re.IGNORECASE),
    re.compile(r"\bbuy now\b", re.IGNORECASE),
    re.compile(r"\bhurry\b", re.IGNORECASE),
    re.compile(r"\burgent\b", re.IGNORECASE),
    re.compile(r"\bdon't miss\b", re.IGNORECASE),
    re.compile(r"\blast chance\b", re.IGNORECASE),
)

DUMMY_STORE_PRODUCTS: tuple[StoreProductSchema, ...] = (
    StoreProductSchema(
        id="dummy-form-check-pack",
        name="1:1 Form Check Pack",
        description="Structured video form review for core barbell and bodyweight movement patterns.",
        price_cents=1900,
        currency="USD",
        who_its_for="People who want practical, education-first support for building healthy routines.",
        who_its_not_for="Not for emergency, crisis, or medical treatment needs; this is educational support only.",
    ),
    StoreProductSchema(
        id="dummy-nutrition-macro-review",
        name="Nutrition Macro Review",
        description="One-time educational breakdown of daily energy and macronutrient distribution.",
        price_cents=2900,
        currency="USD",
        who_its_for="People who want practical, education-first support for building healthy routines.",
        who_its_not_for="Not for emergency, crisis, or medical treatment needs; this is educational support only.",
    ),
    StoreProductSchema(
        id="dummy-travel-training-plan",
        name="Travel & Busy-Week Plan",
        description="Compact 20-minute bodyweight sessions designed for travel weeks and tight schedules.",
        price_cents=1500,
        currency="USD",
        who_its_for="People who want practical, education-first support for building healthy routines.",
        who_its_not_for="Not for emergency, crisis, or medical treatment needs; this is educational support only.",
    ),
)

RECOMMENDATION_RATIONALE = (
    "Suggestions are optional and should be shown in a non-blocking area "
    "(for example, below primary actions) so the main flow is never interrupted."
)


def strip_urgency_language(text: str | None) -> str:
    """Remove manipulative urgency phrases and collapse redundant punctuation/spaces."""
    cleaned = text or ""
    for pattern in URGENCY_PATTERNS:
        cleaned = pattern.sub("", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([.,!?:;])", r"\1", cleaned)
    return cleaned.strip(" \t\r\n-:")


def build_who_its_for(name: str, description: str) -> str:
    del name, description
    return "People who want practical, education-first support for building healthy routines."


def build_who_its_not_for(name: str, description: str) -> str:
    del name, description
    return "Not for emergency, crisis, or medical treatment needs; this is educational support only."


async def get_store_products(session: AsyncSession) -> StoreProductsResponse:
    """Return active non-coercive store products or deterministic demo fallback."""
    rows = list(
        (
            await session.scalars(
                select(Product)
                .where(Product.is_active.is_(True))
                .order_by(Product.created_at.desc())
            )
        ).all()
    )
    if not rows:
        return StoreProductsResponse(items=list(DUMMY_STORE_PRODUCTS))

    items: list[StoreProductSchema] = []
    for prod in rows:
        clean_name = strip_urgency_language(prod.name)
        clean_desc = strip_urgency_language(prod.description)
        items.append(
            StoreProductSchema(
                id=str(prod.id),
                name=clean_name,
                description=clean_desc,
                price_cents=prod.price_cents,
                currency=prod.currency,
                who_its_for=build_who_its_for(clean_name, clean_desc),
                who_its_not_for=build_who_its_not_for(clean_name, clean_desc),
            )
        )
    return StoreProductsResponse(items=items)


def score_product_for_profile(
    product: StoreProductSchema,
    profile: dict[str, Any],
) -> tuple[int, str]:
    """Compute keyword relevance score and passive explanation verbatim matching Node."""
    content = f"{product.name.strip()} {product.description.strip()}".lower()
    primary_goal = str(profile.get("primaryGoal") or "").strip().lower()
    experience = str(profile.get("experienceLevel") or "").strip().lower()
    time_avail = str(profile.get("timeAvailability") or "").strip().lower()
    raw_prefs = profile.get("dietaryPreferences") or []
    preferences = [str(x).lower() for x in raw_prefs] if isinstance(raw_prefs, list) else []

    score = 0
    reasons: list[str] = []

    if any(k in content for k in ("routine", "habit", "consistency", "check-in")) and (
        "consisten" in primary_goal or "habit" in primary_goal
    ):
        score += 2
        reasons.append("It supports consistency and routine-building.")

    if any(k in content for k in ("meal", "nutrition", "food", "grocery")) and (
        "nutrition" in primary_goal or "diet" in primary_goal or "meal" in primary_goal
    ):
        score += 2
        reasons.append("It aligns with your nutrition-focused goal.")

    if any(k in content for k in ("beginner", "starter", "foundational")) and (
        "beginner" in experience or "new" in experience
    ):
        score += 2
        reasons.append("It appears suitable for getting started.")

    if any(k in content for k in ("quick", "simple", "short", "10 minute", "15 minute")) and (
        "30" in time_avail or "20" in time_avail or "15" in time_avail
    ):
        score += 1
        reasons.append("It may fit your limited available time.")

    if preferences and any(pref in content for pref in preferences):
        score += 1
        reasons.append("It matches one of your listed dietary preferences.")

    if score == 0:
        score = 1
        reasons.append("It can be used as an optional educational add-on if helpful.")

    explanation = f"Optional suggestion: {' '.join(reasons)}."
    return score, explanation


async def recommend_store_products(
    session: AsyncSession,
    *,
    user_id: str | None,
    profile: dict[str, Any] | None,
) -> StoreRecommendationsResponse:
    """Validate profile input and return top-2 passive optional product recommendations."""
    if not user_id or not user_id.strip():
        raise AppError(400, "Invalid recommendation payload")
    if not isinstance(profile, dict):
        raise AppError(400, "Invalid recommendation payload")
    if not any(isinstance(profile.get(k), str) and str(profile.get(k)).strip() for k in ("primaryGoal", "experienceLevel", "timeAvailability")):
        raise AppError(400, "Invalid recommendation payload")

    products = (await get_store_products(session)).items
    scored: list[StoreSuggestionSchema] = []
    for product in products:
        score, explanation = score_product_for_profile(product, profile)
        scored.append(
            StoreSuggestionSchema(
                product_id=product.id,
                name=product.name,
                explanation=explanation,
                relevance_score=score,
            )
        )

    scored.sort(key=lambda item: (-item.relevance_score, item.name))
    top_suggestions = scored[:2]

    return StoreRecommendationsResponse(
        optional=True,
        should_show_suggestions=len(top_suggestions) > 0,
        presentation="passive_optional",
        suggestions=top_suggestions,
        rationale=RECOMMENDATION_RATIONALE,
    )


async def get_my_coach_feedback_requests(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> MyCoachFeedbackListResponse:
    """Return latest 20 coach-feedback requests belonging to caller along with product summary."""
    rows = (
        await session.execute(
            select(CoachFeedbackRequest, Product)
            .join(Product, CoachFeedbackRequest.product_id == Product.id)
            .where(CoachFeedbackRequest.user_id == user_id)
            .order_by(CoachFeedbackRequest.created_at.desc())
            .limit(20)
        )
    ).all()

    items = [
        MyCoachFeedbackRequestSchema(
            id=str(req.id),
            user_id=str(req.user_id),
            product_id=str(req.product_id),
            purchase_id=str(req.purchase_id) if req.purchase_id is not None else None,
            topic=req.topic,
            context=req.context,
            preferred_outcome=req.preferred_outcome,
            status=req.status.value,
            coach_reply=req.coach_reply,
            responded_at=req.responded_at,
            created_at=req.created_at,
            updated_at=req.updated_at,
            product=CoachFeedbackProductSummarySchema(id=str(prod.id), name=prod.name),
        )
        for req, prod in rows
    ]
    return MyCoachFeedbackListResponse(items=items)


async def create_store_coach_feedback(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: CreateStoreCoachFeedbackRequest,
    settings: Settings,
) -> CreateStoreCoachFeedbackResponse:
    """Atomically create a Purchase and CoachFeedbackRequest for a coaching store product."""
    product_id_raw = (payload.product_id or "").strip()
    if not product_id_raw:
        raise AppError(400, "productId is required")

    topic_clean = (payload.topic or "").strip()
    if len(topic_clean) < 5:
        raise AppError(400, "topic must be at least 5 characters")

    try:
        product_uuid = uuid.UUID(product_id_raw)
    except ValueError as exc:
        raise AppError(404, "Product not found") from exc

    product = await session.scalar(
        select(Product).where(Product.id == product_uuid, Product.is_active.is_(True)).limit(1)
    )
    if product is None:
        raise AppError(404, "Product not found")

    lowered_name = product.name.lower()
    if not any(token in lowered_name for token in ("coach", "review", "plan")):
        raise AppError(400, "Selected product is not a coach feedback service")

    now = timeutil.utc_now()
    purchase_status = PurchaseStatus.PAID if settings.payments_enabled else PurchaseStatus.PENDING
    purchase = Purchase(
        id=uuid.uuid4(),
        buyer_id=user_id,
        product_id=product.id,
        total_cents=product.price_cents,
        status=purchase_status,
        created_at=now,
        updated_at=now,
    )
    session.add(purchase)
    await session.flush()

    context_clean = payload.context.strip() if isinstance(payload.context, str) and payload.context.strip() else None
    outcome_clean = (
        payload.preferred_outcome.strip()
        if isinstance(payload.preferred_outcome, str) and payload.preferred_outcome.strip()
        else None
    )
    feedback_req = CoachFeedbackRequest(
        id=uuid.uuid4(),
        user_id=user_id,
        product_id=product.id,
        purchase_id=purchase.id,
        topic=topic_clean,
        context=context_clean,
        preferred_outcome=outcome_clean,
        status=CoachFeedbackStatus.REQUESTED,
        created_at=now,
        updated_at=now,
    )
    session.add(feedback_req)
    await session.commit()
    await session.refresh(purchase)
    await session.refresh(feedback_req)

    return CreateStoreCoachFeedbackResponse(
        request=MyCoachFeedbackRequestSchema(
            id=str(feedback_req.id),
            user_id=str(feedback_req.user_id),
            product_id=str(feedback_req.product_id),
            purchase_id=str(feedback_req.purchase_id) if feedback_req.purchase_id is not None else None,
            topic=feedback_req.topic,
            context=feedback_req.context,
            preferred_outcome=feedback_req.preferred_outcome,
            status=feedback_req.status.value,
            coach_reply=feedback_req.coach_reply,
            responded_at=feedback_req.responded_at,
            created_at=feedback_req.created_at,
            updated_at=feedback_req.updated_at,
            product=CoachFeedbackProductSummarySchema(id=str(product.id), name=product.name),
        ),
        purchase=StorePurchaseSummarySchema(
            id=str(purchase.id),
            total_cents=purchase.total_cents,
            purchased_at=purchase.created_at,
        ),
        message="Coach feedback request submitted.",
    )
