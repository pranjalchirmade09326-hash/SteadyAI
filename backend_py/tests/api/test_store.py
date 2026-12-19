from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.enums import CoachFeedbackStatus, PurchaseStatus, UserRole
from app.models.store import CoachFeedbackRequest, Product, Purchase
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase5-store-test-secret-0123456789"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def store_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_env = {k: os.environ.get(k) for k in ("APP_ENV", "DATABASE_URL", "JWT_SECRET", "ALLOW_DEV_AUTH")}
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    os.environ["ALLOW_DEV_AUTH"] = "false"
    get_settings.cache_clear()
    await dispose_engine()
    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in old_env.items():
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


def _make_app(*, payments_enabled: bool = False) -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
            PAYMENTS_ENABLED=payments_enabled,
        )
    )


async def _cleanup_store_rows(user_ids: list[uuid.UUID], product_ids: list[uuid.UUID]) -> None:
    factory = get_session_factory()
    async with factory() as session:
        if user_ids:
            await session.execute(delete(CoachFeedbackRequest).where(CoachFeedbackRequest.user_id.in_(user_ids)))
            await session.execute(delete(Purchase).where(Purchase.buyer_id.in_(user_ids)))
        if product_ids:
            await session.execute(delete(Product).where(Product.id.in_(product_ids)))
        if user_ids:
            await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping store DB tests")
async def test_store_products_recommendations_and_purchase_status_flag(store_db_env: None) -> None:
    del store_db_env
    tag = uuid.uuid4().hex[:8]
    member_id = uuid.uuid4()
    creator_id = uuid.uuid4()
    coach_prod_id = uuid.uuid4()
    non_coach_prod_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=creator_id,
                    email=f"creator-{tag}@example.com",
                    username=f"creator_{tag}",
                    display_name="Store Creator",
                    role=UserRole.ADMIN,
                ),
                User(
                    id=member_id,
                    email=f"buyer-{tag}@example.com",
                    username=f"buyer_{tag}",
                    display_name="Store Buyer",
                    role=UserRole.MEMBER,
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Product(
                    id=coach_prod_id,
                    creator_id=creator_id,
                    name=f"Macro Review Pack ({tag})",
                    description="Limited time! Nutrition and consistency check-in guide.",
                    price_cents=2900,
                    category="wellness-essentials",
                    image_url="https://example.test/macro.png",
                    image_gallery=["https://example.test/macro-1.png"],
                    rating=4.9,
                    review_count=12,
                    benefits=["Clear macro plan"],
                    materials="PDF guide",
                    is_featured=True,
                    is_new_arrival=True,
                    is_active=True,
                ),
                Product(
                    id=non_coach_prod_id,
                    creator_id=creator_id,
                    name=f"Kettlebell Grip Chalk ({tag})",
                    description="Gym accessory",
                    price_cents=900,
                    category="home fitness equipment",
                    is_active=True,
                ),
            ]
        )
        await session.commit()

    try:
        tok = sign_jwt(str(member_id), role="MEMBER", secret=TEST_JWT_SECRET)
        app_pending = _make_app(payments_enabled=False)

        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_pending),
            base_url="http://testserver",
        ) as client:
            unauth_rec = await client.post("/api/store/recommendations", json={"userId": str(member_id), "profile": {}})
            assert unauth_rec.status_code == 401

            products = await client.get("/api/store/products")
            assert products.status_code == 200
            matched = [p for p in products.json()["items"] if tag in p["name"]]
            assert len(matched) == 2
            review_item = next(p for p in matched if "Review" in p["name"])
            assert "limited time" not in review_item["description"].lower()
            assert review_item["category"] == "WELLNESS_ESSENTIALS"
            assert review_item["imageUrl"] == "https://example.test/macro.png"
            assert review_item["imageGallery"] == ["https://example.test/macro-1.png"]
            assert review_item["rating"] == 4.9
            assert review_item["reviewCount"] == 12
            assert review_item["benefits"] == ["Clear macro plan"]
            assert review_item["materials"] == "PDF guide"
            assert review_item["isFeatured"] is True
            assert review_item["isNewArrival"] is True
            chalk_item = next(p for p in matched if "Kettlebell" in p["name"])
            assert chalk_item["category"] == "FITNESS_EQUIPMENT"

            bad_topic = await client.post(
                "/api/store/coach-feedback",
                json={"productId": str(coach_prod_id), "topic": "hi"},
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert bad_topic.status_code == 400

            non_coach = await client.post(
                "/api/store/coach-feedback",
                json={"productId": str(non_coach_prod_id), "topic": "Grip strength question"},
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert non_coach.status_code == 400

            pending_res = await client.post(
                "/api/store/coach-feedback",
                json={
                    "productId": str(coach_prod_id),
                    "topic": "Deadlift macro recovery plan",
                    "context": "High fatigue",
                },
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert pending_res.status_code == 201
            p_id_pending = uuid.UUID(pending_res.json()["purchase"]["id"])
            assert pending_res.json()["request"]["status"] == CoachFeedbackStatus.REQUESTED.value

            mine = await client.get("/api/store/coach-feedback/my", headers={"Authorization": f"Bearer {tok}"})
            assert mine.status_code == 200
            assert len(mine.json()["items"]) == 1
            assert mine.json()["items"][0]["product"]["id"] == str(coach_prod_id)

        app_paid = _make_app(payments_enabled=True)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app_paid),
            base_url="http://testserver",
        ) as client:
            paid_res = await client.post(
                "/api/store/coach-feedback",
                json={"productId": str(coach_prod_id), "topic": "Squat depth check-in"},
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert paid_res.status_code == 201
            p_id_paid = uuid.UUID(paid_res.json()["purchase"]["id"])

        async with factory() as verify_session:
            p_pending = await verify_session.scalar(select(Purchase).where(Purchase.id == p_id_pending))
            p_paid = await verify_session.scalar(select(Purchase).where(Purchase.id == p_id_paid))
            assert p_pending is not None and p_pending.status == PurchaseStatus.PENDING
            assert isinstance(p_pending.order_id, uuid.UUID)
            assert p_paid is not None and p_paid.status == PurchaseStatus.PAID
            assert isinstance(p_paid.order_id, uuid.UUID)
    finally:
        await _cleanup_store_rows([member_id, creator_id], [coach_prod_id, non_coach_prod_id])


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping store empty DB test")
async def test_store_products_returns_empty_list_when_catalog_empty(store_db_env: None) -> None:
    del store_db_env
    # Verify Decision D3: no dummy demo catalog returned when DB catalog has 0 active products
    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    factory = get_session_factory()
    async with factory() as session:
        session.add(User(id=uid, email=f"empty_store_{tag}@example.com", username=f"es_{tag}", role=UserRole.MEMBER))
        await session.commit()

    tok = sign_jwt(str(uid), role="MEMBER", secret=TEST_JWT_SECRET)
    app = _make_app(payments_enabled=False)
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            res = await client.get("/api/store/products")
            assert res.status_code == 200
            assert res.json() == {"items": []}

            rec = await client.post(
                "/api/store/recommendations",
                json={"userId": str(uid), "profile": {"primaryGoal": "consistency"}},
                headers={"Authorization": f"Bearer {tok}"},
            )
            assert rec.status_code == 200
            assert rec.json() == {
                "optional": True,
                "shouldShowSuggestions": False,
                "presentation": "passive_optional",
                "suggestions": [],
                "rationale": "No active products are available right now; continue the core user flow without interruption.",
            }
    finally:
        await _cleanup_store_rows([uid], [])
