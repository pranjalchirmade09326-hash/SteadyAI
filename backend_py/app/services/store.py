from __future__ import annotations

import datetime as dt
import re
import uuid
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core import timeutil
from app.core.config import Settings
from app.core.errors import AppError
from app.models.enums import CoachFeedbackStatus, PurchaseStatus
from app.models.store import (
    CoachFeedbackRequest,
    Product,
    Purchase,
    StoreCartItem,
    StoreOrder,
    WishlistItem,
)
from app.schemas.store import (
    CoachFeedbackProductSummarySchema,
    CreateStoreCoachFeedbackRequest,
    CreateStoreCoachFeedbackResponse,
    LegacyOrderItemSchema,
    MyCoachFeedbackListResponse,
    MyCoachFeedbackRequestSchema,
    OrderProductSummarySchema,
    StoreCartItemResponse,
    StoreCartItemSchema,
    StoreCartResponse,
    StoreCheckoutResponse,
    StoreMessageResponse,
    StoreOrderGroupSchema,
    StoreOrdersListResponse,
    StoreProductDetailSchema,
    StoreProductFullSchema,
    StoreProductSchema,
    StoreProductsResponse,
    StorePurchaseOrderItemSchema,
    StorePurchaseSummarySchema,
    StoreRecommendationsResponse,
    StoreSuggestionSchema,
    StoreWishlistCreatedItemSchema,
    StoreWishlistItemSchema,
    StoreWishlistResponse,
    StoreWishlistUpsertResponse,
    WishlistProductSummarySchema,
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

RECOMMENDATION_RATIONALE = (
    "Suggestions are optional and should be shown in a non-blocking area "
    "(for example, below primary actions) so the main flow is never interrupted."
)
EMPTY_CATALOG_RATIONALE = (
    "No active products are available right now; continue the core user flow without interruption."
)

_STORE_CATEGORIES = frozenset(
    {
        "NUTRITION",
        "HYDRATION",
        "FITNESS_EQUIPMENT",
        "WELLNESS_ESSENTIALS",
        "HEALTHY_LIFESTYLE",
        "RECOVERY_SELF_CARE",
    }
)
_ANY_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_UUID_V1_8_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_CHECKOUT_FIELDS = (
    "customerName",
    "customerEmail",
    "deliveryAddress",
    "deliveryCity",
    "deliveryPostalCode",
    "deliveryCountry",
)
_INT4_MAX = 2_147_483_647


def _parse_canonical_uuid(value: str) -> uuid.UUID | None:
    if not _ANY_UUID_RE.match(value):
        return None
    return uuid.UUID(value)


def _as_utc(value: dt.datetime) -> dt.datetime:
    return value.replace(tzinfo=dt.UTC) if value.tzinfo is None else value.astimezone(dt.UTC)


def _serialize_full_product(prod: Product) -> StoreProductFullSchema:
    return StoreProductFullSchema(
        id=str(prod.id),
        creator_id=str(prod.creator_id),
        name=prod.name,
        description=prod.description,
        price_cents=prod.price_cents,
        currency=prod.currency,
        category=prod.category,
        gallery_urls=list(prod.gallery_urls),
        image_url=prod.image_url,
        image_gallery=list(prod.image_gallery),
        rating=prod.rating,
        review_count=prod.review_count,
        benefits=list(prod.benefits),
        materials=prod.materials,
        ingredients_or_materials=prod.ingredients_or_materials,
        short_description=prod.short_description,
        stock_count=prod.stock_count,
        is_featured=prod.is_featured,
        is_new_arrival=prod.is_new_arrival,
        is_popular=prod.is_popular,
        is_recommended=prod.is_recommended,
        is_active=prod.is_active,
        created_at=prod.created_at,
        updated_at=prod.updated_at,
    )


def _serialize_cart_item(item: StoreCartItem, prod: Product) -> StoreCartItemSchema:
    return StoreCartItemSchema(
        id=str(item.id),
        user_id=str(item.user_id),
        product_id=str(item.product_id),
        quantity=item.quantity,
        created_at=item.created_at,
        updated_at=item.updated_at,
        product=_serialize_full_product(prod),
    )


def _serialize_purchase_item(purchase: Purchase, prod: Product) -> StorePurchaseOrderItemSchema:
    return StorePurchaseOrderItemSchema(
        id=str(purchase.id),
        order_id=str(purchase.order_id),
        buyer_id=str(purchase.buyer_id),
        product_id=str(purchase.product_id),
        quantity=purchase.quantity,
        total_cents=purchase.total_cents,
        status=purchase.status.value,
        customer_name=purchase.customer_name,
        customer_email=purchase.customer_email,
        delivery_address=purchase.delivery_address,
        delivery_city=purchase.delivery_city,
        delivery_postal_code=purchase.delivery_postal_code,
        delivery_country=purchase.delivery_country,
        purchased_at=purchase.purchased_at,
        created_at=purchase.created_at,
        updated_at=purchase.updated_at,
        product=OrderProductSummarySchema(
            id=str(prod.id),
            name=prod.name,
            image_url=prod.image_url,
            currency=prod.currency,
        ),
    )


def validate_add_cart_payload(raw: Any) -> tuple[uuid.UUID, int]:
    """Validate POST /api/store/cart payload mirroring Node plus D1 invalid-UUID 400."""
    if not isinstance(raw, dict):
        raise AppError(400, "productId is required")
    product_id = raw.get("productId")
    if not isinstance(product_id, str):
        raise AppError(400, "productId is required")
    raw_qty = raw.get("quantity")
    quantity = 1 if raw_qty is None else raw_qty
    if type(quantity) is not int or quantity < 1 or quantity > 20:
        raise AppError(400, "quantity must be a whole number between 1 and 20")
    product_uuid = _parse_canonical_uuid(product_id)
    if product_uuid is None:
        raise AppError(400, "A valid productId is required.")
    return product_uuid, quantity


def validate_update_cart_payload(raw: Any) -> int:
    """Validate PATCH /api/store/cart/:productId payload."""
    if not isinstance(raw, dict):
        raise AppError(400, "quantity must be a whole number between 1 and 20")
    quantity = raw.get("quantity")
    if type(quantity) is not int or quantity < 1 or quantity > 20:
        raise AppError(400, "quantity must be a whole number between 1 and 20")
    return quantity


def validate_add_wishlist_payload(raw: Any) -> uuid.UUID:
    """Validate POST /api/store/wishlist payload matching Node UUID v1-v8 regex."""
    if not isinstance(raw, dict):
        raise AppError(400, "A valid productId is required.")
    product_id = raw.get("productId")
    if not isinstance(product_id, str) or not _UUID_V1_8_RE.match(product_id):
        raise AppError(400, "A valid productId is required.")
    return uuid.UUID(product_id)


def validate_checkout_payload(raw: Any) -> dict[str, str]:
    """Validate POST /api/store/checkout delivery fields mirroring Node validation."""
    if not isinstance(raw, dict):
        raise AppError(400, "Complete each delivery field using 1 to 160 characters.")
    trimmed: dict[str, str] = {}
    for key in _CHECKOUT_FIELDS:
        val = raw.get(key)
        if not isinstance(val, str):
            raise AppError(400, "Complete each delivery field using 1 to 160 characters.")
        cleaned = val.strip()
        if not cleaned or len(cleaned) > 160:
            raise AppError(400, "Complete each delivery field using 1 to 160 characters.")
        trimmed[key] = cleaned
    if not _EMAIL_RE.match(trimmed["customerEmail"]):
        raise AppError(400, "Enter a valid email address.")
    trimmed["customerEmail"] = trimmed["customerEmail"].lower()
    return trimmed


def normalize_store_category(value: str) -> str:
    """Mirror Node normalizeStoreCategory in src/services/store-product.service.ts."""
    normalized = re.sub(r"[\s-]+", "_", value.strip().upper())
    if normalized in _STORE_CATEGORIES:
        return normalized
    if "FITNESS" in normalized or "EQUIPMENT" in normalized:
        return "FITNESS_EQUIPMENT"
    if "RECOVERY" in normalized or "SELF_CARE" in normalized:
        return "RECOVERY_SELF_CARE"
    return "HEALTHY_LIFESTYLE"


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
    """Return active non-coercive store products (empty list when catalog is empty, Decision D3)."""
    rows = list(
        (
            await session.scalars(
                select(Product)
                .where(Product.is_active.is_(True))
                .order_by(Product.created_at.desc())
            )
        ).all()
    )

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
                category=normalize_store_category(prod.category),
                image_url=prod.image_url,
                image_gallery=list(prod.image_gallery),
                rating=prod.rating,
                review_count=prod.review_count,
                benefits=list(prod.benefits),
                materials=prod.materials,
                is_featured=prod.is_featured,
                is_new_arrival=prod.is_new_arrival,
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
    if not products:
        return StoreRecommendationsResponse(
            optional=True,
            should_show_suggestions=False,
            presentation="passive_optional",
            suggestions=[],
            rationale=EMPTY_CATALOG_RATIONALE,
        )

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
        order_id=uuid.uuid4(),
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


async def get_store_product_detail(
    session: AsyncSession,
    product_id_raw: str,
) -> StoreProductDetailSchema:
    """Return active product detail (14 fields, category normalized, raw name/description; D1 404 on bad UUID)."""
    product_uuid = _parse_canonical_uuid(product_id_raw)
    if product_uuid is None:
        raise AppError(404, "Product not found")
    prod = await session.scalar(
        select(Product).where(Product.id == product_uuid, Product.is_active.is_(True)).limit(1)
    )
    if prod is None:
        raise AppError(404, "Product not found")
    return StoreProductDetailSchema(
        id=str(prod.id),
        name=prod.name,
        description=prod.description,
        price_cents=prod.price_cents,
        currency=prod.currency,
        category=normalize_store_category(prod.category),
        image_url=prod.image_url,
        image_gallery=list(prod.image_gallery),
        rating=prod.rating,
        review_count=prod.review_count,
        benefits=list(prod.benefits),
        materials=prod.materials,
        is_featured=prod.is_featured,
        is_new_arrival=prod.is_new_arrival,
    )


async def get_store_cart(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> StoreCartResponse:
    """Return caller's active cart items and server-computed subtotal/total."""
    rows = (
        await session.execute(
            select(StoreCartItem, Product)
            .join(Product, StoreCartItem.product_id == Product.id)
            .where(StoreCartItem.user_id == user_id, Product.is_active.is_(True))
            .order_by(StoreCartItem.created_at.asc(), StoreCartItem.id.asc())
        )
    ).all()
    items = [_serialize_cart_item(item, prod) for item, prod in rows]
    subtotal_cents = sum(prod.price_cents * item.quantity for item, prod in rows)
    return StoreCartResponse(items=items, subtotal_cents=subtotal_cents, total_cents=subtotal_cents)


async def add_to_store_cart(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    raw_body: Any,
) -> StoreCartItemResponse:
    """Atomically add/increment a cart item enforcing max 20 units per product."""
    product_uuid, quantity = validate_add_cart_payload(raw_body)
    product = await session.scalar(
        select(Product).where(Product.id == product_uuid, Product.is_active.is_(True)).limit(1)
    )
    if product is None:
        raise AppError(404, "Product not found")

    now = timeutil.utc_now()
    upsert_stmt = (
        pg_insert(StoreCartItem)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            product_id=product_uuid,
            quantity=quantity,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[StoreCartItem.user_id, StoreCartItem.product_id],
            set_={
                "quantity": StoreCartItem.quantity + quantity,
                "updatedAt": now,
            },
            where=(StoreCartItem.quantity + quantity <= 20),
        )
        .returning(StoreCartItem.id)
    )
    upserted_id = await session.scalar(upsert_stmt)
    if upserted_id is None:
        await session.rollback()
        raise AppError(400, "A maximum of 20 units per product can be added.")
    await session.commit()

    item = (
        await session.execute(select(StoreCartItem).where(StoreCartItem.id == upserted_id))
    ).scalar_one()
    return StoreCartItemResponse(item=_serialize_cart_item(item, product))


async def update_store_cart_item(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id_raw: str,
    raw_body: Any,
) -> StoreMessageResponse:
    """Update quantity of an existing cart item (D1: non-UUID returns 404)."""
    quantity = validate_update_cart_payload(raw_body)
    product_uuid = _parse_canonical_uuid(product_id_raw)
    if product_uuid is None:
        raise AppError(404, "Cart item not found")
    result = await session.execute(
        update(StoreCartItem)
        .where(StoreCartItem.user_id == user_id, StoreCartItem.product_id == product_uuid)
        .values(quantity=quantity, updated_at=timeutil.utc_now())
        .returning(StoreCartItem.id)
    )
    if result.first() is None:
        await session.rollback()
        raise AppError(404, "Cart item not found")
    await session.commit()
    return StoreMessageResponse(message="Cart quantity updated.")


async def delete_store_cart_item(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id_raw: str,
) -> None:
    """Remove product from cart (idempotent 204 including non-UUID per D1)."""
    product_uuid = _parse_canonical_uuid(product_id_raw)
    if product_uuid is None:
        return
    await session.execute(
        delete(StoreCartItem).where(
            StoreCartItem.user_id == user_id,
            StoreCartItem.product_id == product_uuid,
        )
    )
    await session.commit()


async def get_store_wishlist(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> StoreWishlistResponse:
    """Return caller's wishlist items ordered newest-first (includes inactive products per Node)."""
    rows = (
        await session.execute(
            select(WishlistItem, Product)
            .join(Product, WishlistItem.product_id == Product.id)
            .where(WishlistItem.user_id == user_id)
            .order_by(WishlistItem.created_at.desc(), WishlistItem.id.desc())
        )
    ).all()
    items = [
        StoreWishlistItemSchema(
            id=str(item.id),
            user_id=str(item.user_id),
            product_id=str(item.product_id),
            created_at=item.created_at,
            product=WishlistProductSummarySchema(
                id=str(prod.id),
                name=prod.name,
                image_url=prod.image_url,
                price_cents=prod.price_cents,
                currency=prod.currency,
            ),
        )
        for item, prod in rows
    ]
    return StoreWishlistResponse(items=items)


async def add_to_store_wishlist(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    raw_body: Any,
) -> StoreWishlistUpsertResponse:
    """Idempotently save an active product to caller's wishlist."""
    product_uuid = validate_add_wishlist_payload(raw_body)
    product = await session.scalar(
        select(Product.id).where(Product.id == product_uuid, Product.is_active.is_(True)).limit(1)
    )
    if product is None:
        raise AppError(404, "Product not found")

    stmt = (
        pg_insert(WishlistItem)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            product_id=product_uuid,
            created_at=timeutil.utc_now(),
        )
        .on_conflict_do_nothing(index_elements=[WishlistItem.user_id, WishlistItem.product_id])
    )
    await session.execute(stmt)
    await session.commit()
    item = (
        await session.execute(
            select(WishlistItem).where(
                WishlistItem.user_id == user_id,
                WishlistItem.product_id == product_uuid,
            )
        )
    ).scalar_one()
    return StoreWishlistUpsertResponse(
        item=StoreWishlistCreatedItemSchema(id=str(item.id), product_id=str(item.product_id))
    )


async def delete_store_wishlist_item(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    product_id_raw: str,
) -> None:
    """Remove product from wishlist (idempotent 204 including non-UUID per D1)."""
    product_uuid = _parse_canonical_uuid(product_id_raw)
    if product_uuid is None:
        return
    await session.execute(
        delete(WishlistItem).where(
            WishlistItem.user_id == user_id,
            WishlistItem.product_id == product_uuid,
        )
    )
    await session.commit()


async def get_my_store_orders(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
) -> StoreOrdersListResponse:
    """Return merged grouped Purchase orders and legacy StoreOrder rows sorted newest-first."""
    purchase_rows = (
        await session.execute(
            select(Purchase, Product)
            .join(Product, Purchase.product_id == Product.id)
            .where(Purchase.buyer_id == user_id)
            .order_by(Purchase.created_at.desc(), Purchase.id.desc())
            .limit(100)
        )
    ).all()
    legacy_orders = list(
        (
            await session.scalars(
                select(StoreOrder)
                .where(StoreOrder.user_id == user_id)
                .options(selectinload(StoreOrder.items))
                .order_by(StoreOrder.created_at.desc(), StoreOrder.id.desc())
                .limit(100)
            )
        ).all()
    )

    order_map: dict[str, StoreOrderGroupSchema] = {}
    for purchase, prod in purchase_rows:
        oid = str(purchase.order_id)
        group = order_map.get(oid)
        if group is None:
            group = StoreOrderGroupSchema(
                order_id=oid,
                created_at=purchase.created_at,
                status=purchase.status.value,
                total_cents=0,
                items=[],
            )
            order_map[oid] = group
        group.total_cents += purchase.total_cents
        group.items.append(_serialize_purchase_item(purchase, prod))

    existing_groups = [
        StoreOrderGroupSchema(
            order_id=str(order.id),
            created_at=order.created_at,
            status=order.status.value,
            total_cents=order.total_cents,
            items=[
                LegacyOrderItemSchema(
                    id=str(item.id),
                    quantity=item.quantity,
                    total_cents=item.total_cents,
                    product=OrderProductSummarySchema(
                        id=str(item.product_id),
                        name=item.product_name,
                        image_url=item.product_image_url,
                        currency=order.currency,
                    ),
                )
                for item in sorted(order.items, key=lambda row: str(row.id))
            ],
        )
        for order in legacy_orders
    ]
    merged = [*order_map.values(), *existing_groups]
    merged.sort(key=lambda entry: _as_utc(entry.created_at), reverse=True)
    return StoreOrdersListResponse(items=merged)


async def checkout_store_cart(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    raw_body: Any,
) -> StoreCheckoutResponse:
    """Create grouped PENDING demo Purchase rows and clear caller's cart in one locked transaction."""
    delivery = validate_checkout_payload(raw_body)
    locked_items = list(
        (
            await session.scalars(
                select(StoreCartItem)
                .where(StoreCartItem.user_id == user_id)
                .order_by(StoreCartItem.id.asc())
                .with_for_update()
            )
        ).all()
    )
    if not locked_items:
        await session.rollback()
        raise AppError(409, "Your cart is empty.")

    locked_items.sort(key=lambda row: (_as_utc(row.created_at), str(row.id)))
    product_ids = [row.product_id for row in locked_items]
    products = list(
        (
            await session.scalars(
                select(Product).where(Product.id.in_(product_ids), Product.is_active.is_(True))
            )
        ).all()
    )
    prod_map = {prod.id: prod for prod in products}
    active_cart = [(item, prod_map[item.product_id]) for item in locked_items if item.product_id in prod_map]
    if not active_cart:
        await session.rollback()
        raise AppError(409, "Your cart is empty.")

    total_cents = sum(prod.price_cents * item.quantity for item, prod in active_cart)
    if total_cents <= 0 or total_cents > _INT4_MAX:
        await session.rollback()
        raise AppError(400, "Cart total is not valid.")

    order_id = uuid.uuid4()
    now = timeutil.utc_now()
    created_pairs: list[tuple[Purchase, Product]] = []
    for item, prod in active_cart:
        line_total = prod.price_cents * item.quantity
        purchase = Purchase(
            id=uuid.uuid4(),
            order_id=order_id,
            buyer_id=user_id,
            product_id=prod.id,
            quantity=item.quantity,
            total_cents=line_total,
            status=PurchaseStatus.PENDING,
            customer_name=delivery["customerName"],
            customer_email=delivery["customerEmail"],
            delivery_address=delivery["deliveryAddress"],
            delivery_city=delivery["deliveryCity"],
            delivery_postal_code=delivery["deliveryPostalCode"],
            delivery_country=delivery["deliveryCountry"],
            purchased_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add(purchase)
        created_pairs.append((purchase, prod))

    await session.execute(delete(StoreCartItem).where(StoreCartItem.user_id == user_id))
    await session.commit()

    return StoreCheckoutResponse(
        order_id=str(order_id),
        total_cents=total_cents,
        items=[_serialize_purchase_item(purchase, prod) for purchase, prod in created_pairs],
        demo_checkout=True,
        payment_status="NOT_PROCESSED",
        message="Demo order confirmed. No payment was collected.",
    )
