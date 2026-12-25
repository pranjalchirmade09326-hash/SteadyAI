from __future__ import annotations

import asyncio
import datetime as dt
import os
import uuid

import httpx
import pytest
from sqlalchemy import delete, select

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.security import sign_jwt
from app.main import create_app
from app.models.enums import PurchaseStatus, StoreOrderStatus, UserRole
from app.models.store import Product, Purchase, StoreCartItem, StoreOrder, StoreOrderItem, WishlistItem
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
SECRET = "c2b-api-test-jwt-secret-0123456789abcdef"


def _make_app() -> httpx.ASGITransport:
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=SECRET,
            ALLOW_DEV_AUTH=False,
            PAYMENTS_ENABLED=False,
        )
    )
    return httpx.ASGITransport(app=app)


@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_c2b_store_routes_end_to_end_and_d1_non_uuid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()

    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    creator_id = uuid.uuid4()
    p_active = uuid.uuid4()
    p_zero_stock = uuid.uuid4()
    p_inactive = uuid.uuid4()
    legacy_order_id = uuid.uuid4()
    legacy_item_id = uuid.uuid4()
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=creator_id, email=f"c2bc_{tag}@test.local", username=f"c2bc_{tag}", role=UserRole.ADMIN),
                User(id=uid, email=f"c2bu_{tag}@test.local", username=f"c2bu_{tag}", role=UserRole.MEMBER),
            ]
        )
        await session.flush()
        session.add_all(
            [
                Product(
                    id=p_active,
                    creator_id=creator_id,
                    name="Limited time Recovery Roller",
                    description="Hurry! Beginner foam roller",
                    price_cents=2500,
                    category="recovery self-care",
                    stock_count=10,
                    is_active=True,
                ),
                Product(
                    id=p_zero_stock,
                    creator_id=creator_id,
                    name="Zero Stock Guide",
                    description="Digital guide",
                    price_cents=1500,
                    category="nutrition",
                    stock_count=0,
                    is_active=True,
                ),
                Product(
                    id=p_inactive,
                    creator_id=creator_id,
                    name="Inactive Band",
                    description="Hidden",
                    price_cents=1200,
                    category="fitness gear",
                    stock_count=5,
                    is_active=False,
                ),
                StoreOrder(
                    id=legacy_order_id,
                    user_id=uid,
                    order_number=f"ORD-C2B-T-{tag}",
                    status=StoreOrderStatus.CONFIRMED,
                    subtotal_cents=1500,
                    total_cents=1500,
                    currency="USD",
                    customer_name="Buyer",
                    customer_email=f"c2bu_{tag}@test.local",
                    shipping_address="1 Main",
                    city="Austin",
                    state="TX",
                    postal_code="78701",
                    country="US",
                    created_at=now - dt.timedelta(days=2),
                    updated_at=now - dt.timedelta(days=2),
                ),
            ]
        )
        await session.flush()
        session.add_all(
            [
                StoreOrderItem(
                    id=legacy_item_id,
                    order_id=legacy_order_id,
                    product_id=p_inactive,
                    product_name="Legacy Hidden Band",
                    unit_price_cents=1500,
                    quantity=1,
                    total_cents=1500,
                ),
                StoreCartItem(user_id=uid, product_id=p_inactive, quantity=1),
                WishlistItem(user_id=uid, product_id=p_inactive),
            ]
        )
        await session.commit()

    tok = sign_jwt(str(uid), email=f"c2bu_{tag}@test.local", role="MEMBER", secret=SECRET)
    headers = {"Authorization": f"Bearer {tok}"}
    delivery = {
        "customerName": "  Jane Buyer ",
        "customerEmail": "  JANE@Example.COM ",
        "deliveryAddress": " 1 Main St ",
        "deliveryCity": " Austin ",
        "deliveryPostalCode": " 78701 ",
        "deliveryCountry": " US ",
    }

    try:
        async with httpx.AsyncClient(transport=_make_app(), base_url="http://testserver") as client:
            # 1. Public product detail: raw name/desc (no urgency strip), normalized category, 14 keys only, D1 404
            r_det = await client.get(f"/api/store/products/{p_active}")
            assert r_det.status_code == 200
            body_det = r_det.json()
            assert body_det["name"] == "Limited time Recovery Roller"
            assert body_det["description"] == "Hurry! Beginner foam roller"
            assert body_det["category"] == "RECOVERY_SELF_CARE"
            assert len(body_det) == 14
            assert "creatorId" not in body_det and "stockCount" not in body_det and "whoItsFor" not in body_det
            assert (await client.get(f"/api/store/products/{p_inactive}")).status_code == 404
            r_bad_det = await client.get("/api/store/products/not-a-uuid")
            assert r_bad_det.status_code == 404
            assert r_bad_det.json() == {"error": "Product not found"}

            # 2. D1 non-UUID checks across cart/wishlist + text/plain JSON-string rejections
            r_bad_cart_post = await client.post("/api/store/cart", headers=headers, json={"productId": "not-a-uuid"})
            assert r_bad_cart_post.status_code == 400
            r_bad_cart_patch = await client.patch("/api/store/cart/not-a-uuid", headers=headers, json={"quantity": 2})
            assert r_bad_cart_patch.status_code == 404
            r_bad_cart_del = await client.delete("/api/store/cart/not-a-uuid", headers=headers)
            assert r_bad_cart_del.status_code == 204 and r_bad_cart_del.content == b""
            r_bad_wish_del = await client.delete("/api/store/wishlist/not-a-uuid", headers=headers)
            assert r_bad_wish_del.status_code == 204 and r_bad_wish_del.content == b""
            assert (
                await client.post(
                    "/api/store/cart",
                    headers={**headers, "Content-Type": "text/plain"},
                    content=f'{{"productId":"{p_active}","quantity":1}}'.encode(),
                )
            ).status_code == 400
            assert (
                await client.patch(
                    f"/api/store/cart/{p_active}",
                    headers={**headers, "Content-Type": "text/plain"},
                    content=b'{"quantity":2}',
                )
            ).status_code == 400
            assert (
                await client.post(
                    "/api/store/wishlist",
                    headers={**headers, "Content-Type": "text/plain"},
                    content=f'{{"productId":"{p_active}"}}'.encode(),
                )
            ).status_code == 400
            assert (
                await client.post(
                    "/api/store/checkout",
                    headers={**headers, "Content-Type": "text/plain"},
                    content=b'{"customerName":"A","customerEmail":"a@b.co","deliveryAddress":"x","deliveryCity":"y","deliveryPostalCode":"1","deliveryCountry":"US"}',
                )
            ).status_code == 400

            # 3. Wishlist keeps inactive product; cart hides inactive product
            r_wish = await client.get("/api/store/wishlist", headers=headers)
            assert r_wish.status_code == 200
            assert [it["productId"] for it in r_wish.json()["items"]] == [str(p_inactive)]

            r_cart0 = await client.get("/api/store/cart", headers=headers)
            assert r_cart0.status_code == 200
            assert r_cart0.json() == {"items": [], "subtotalCents": 0, "totalCents": 0}

            # 4. Checkout ignores client total/status, allows stockCount=0 (Node parity), clears inactive cart row
            r_add1 = await client.post(
                "/api/store/cart",
                headers=headers,
                json={"productId": str(p_active), "quantity": 2, "priceCents": 1},
            )
            assert r_add1.status_code == 200
            r_add2 = await client.post(
                "/api/store/cart",
                headers=headers,
                json={"productId": str(p_zero_stock), "quantity": 1},
            )
            assert r_add2.status_code == 200
            r_co = await client.post(
                "/api/store/checkout",
                headers=headers,
                json={**delivery, "totalCents": 1, "status": "PAID"},
            )
            assert r_co.status_code == 201
            co_body = r_co.json()
            uuid.UUID(co_body["orderId"])
            assert co_body["totalCents"] == 2 * 2500 + 1500
            assert co_body["demoCheckout"] is True
            assert co_body["paymentStatus"] == "NOT_PROCESSED"
            assert len(co_body["items"]) == 2
            assert {it["orderId"] for it in co_body["items"]} == {co_body["orderId"]}
            assert {it["status"] for it in co_body["items"]} == {PurchaseStatus.PENDING.value}
            assert co_body["items"][0]["customerEmail"] == "jane@example.com"

            # Second checkout returns 409; inactive cart row was also cleared
            assert (await client.post("/api/store/checkout", headers=headers, json=delivery)).status_code == 409
            async with factory() as verify:
                leftover_cart = (await verify.execute(select(StoreCartItem).where(StoreCartItem.user_id == uid))).scalars().all()
                assert leftover_cart == []

            # Orders/my combines grouped Purchase + legacy StoreOrder newest-first
            r_orders = await client.get("/api/store/orders/my", headers=headers)
            assert r_orders.status_code == 200
            order_items = r_orders.json()["items"]
            assert [o["orderId"] for o in order_items] == [co_body["orderId"], str(legacy_order_id)]
            assert order_items[0]["totalCents"] == 6500
            assert len(order_items[0]["items"]) == 2
            assert order_items[1]["status"] == "CONFIRMED"
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(Purchase).where(Purchase.buyer_id == uid))
            await cleanup.execute(delete(StoreOrderItem).where(StoreOrderItem.order_id == legacy_order_id))
            await cleanup.execute(delete(StoreOrder).where(StoreOrder.id == legacy_order_id))
            await cleanup.execute(delete(StoreCartItem).where(StoreCartItem.user_id == uid))
            await cleanup.execute(delete(WishlistItem).where(WishlistItem.user_id == uid))
            await cleanup.execute(delete(Product).where(Product.id.in_([p_active, p_zero_stock, p_inactive])))
            await cleanup.execute(delete(User).where(User.id.in_([uid, creator_id])))
            await cleanup.commit()
        await dispose_engine()
        get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_c2b_concurrent_cart_add_and_checkout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()

    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    creator_id = uuid.uuid4()
    product_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=creator_id, email=f"cc_{tag}@test.local", username=f"cc_{tag}", role=UserRole.ADMIN),
                User(id=uid, email=f"cu_{tag}@test.local", username=f"cu_{tag}", role=UserRole.MEMBER),
            ]
        )
        await session.flush()
        session.add(
            Product(
                id=product_id,
                creator_id=creator_id,
                name="Concurrent Test Item",
                description="Race check",
                price_cents=1000,
                is_active=True,
            )
        )
        await session.commit()

    tok = sign_jwt(str(uid), email=f"cu_{tag}@test.local", role="MEMBER", secret=SECRET)
    headers = {"Authorization": f"Bearer {tok}"}
    delivery = {
        "customerName": "Race User",
        "customerEmail": "race@example.com",
        "deliveryAddress": "1 Race Way",
        "deliveryCity": "Austin",
        "deliveryPostalCode": "78701",
        "deliveryCountry": "US",
    }

    try:
        async with httpx.AsyncClient(transport=_make_app(), base_url="http://testserver") as client:
            # 1. Two concurrent adds of qty=12 (cumulative 24 > 20): exactly one 200 and one 400
            r_add1, r_add2 = await asyncio.gather(
                client.post("/api/store/cart", headers=headers, json={"productId": str(product_id), "quantity": 12}),
                client.post("/api/store/cart", headers=headers, json={"productId": str(product_id), "quantity": 12}),
            )
            assert sorted((r_add1.status_code, r_add2.status_code)) == [200, 400]
            async with factory() as check1:
                row = (
                    await check1.execute(
                        select(StoreCartItem).where(
                            StoreCartItem.user_id == uid,
                            StoreCartItem.product_id == product_id,
                        )
                    )
                ).scalar_one()
                assert row.quantity == 12

            # 2. Two concurrent checkouts of the same cart: exactly one 201 and one 409
            r_co1, r_co2 = await asyncio.gather(
                client.post("/api/store/checkout", headers=headers, json=delivery),
                client.post("/api/store/checkout", headers=headers, json=delivery),
            )
            assert sorted((r_co1.status_code, r_co2.status_code)) == [201, 409]
            async with factory() as check2:
                purchases = (await check2.execute(select(Purchase).where(Purchase.buyer_id == uid))).scalars().all()
                assert len(purchases) == 1
                assert purchases[0].total_cents == 12000
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(Purchase).where(Purchase.buyer_id == uid))
            await cleanup.execute(delete(StoreCartItem).where(StoreCartItem.user_id == uid))
            await cleanup.execute(delete(Product).where(Product.id == product_id))
            await cleanup.execute(delete(User).where(User.id.in_([uid, creator_id])))
            await cleanup.commit()
        await dispose_engine()
        get_settings.cache_clear()
