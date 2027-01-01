from __future__ import annotations

import datetime as dt
import os
import uuid

import httpx
import pytest
from sqlalchemy import delete, select, text

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.rate_limit import limiter
from app.core.security import hash_password, sign_jwt, verify_password
from app.main import create_app
from app.models.agent import AssistantConversation, AssistantMessage
from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
from app.models.check_in import DailyWellnessCheckIn
from app.models.enums import (
    AssistantMessageRole,
    ChallengeStatus,
    DailyParticipationStatus,
    HealthProvider,
    HealthRecordType,
    NotificationDeliveryStatus,
    NotificationType,
    NutritionInputType,
    ParticipationStatus,
    PurchaseStatus,
    StoreOrderStatus,
    UserRole,
)
from app.models.health import HealthRecord, UserHealthConnection
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.nutrition import (
    NutritionDailySummary,
    NutritionEntry,
    NutritionHealthCorrelation,
    UserNutritionGoal,
    WaterIntakeLog,
)
from app.models.store import Product, Purchase, StoreCartItem, StoreOrder, WishlistItem
from app.models.user import User, UserApiKeys, Workspace

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
SECRET = "c2a-api-test-jwt-secret-0123456789abcdef"


def _make_app() -> httpx.ASGITransport:
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )
    return httpx.ASGITransport(app=app)


@pytest.mark.asyncio
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set")
async def test_c2a_routes_end_to_end_and_delete_transaction(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()
    limiter.reset()

    tag = uuid.uuid4().hex[:8]
    uid = uuid.uuid4()
    other_uid = uuid.uuid4()
    nopw_uid = uuid.uuid4()
    group_id = uuid.uuid4()
    active_cid = uuid.uuid4()
    inactive_cid = uuid.uuid4()
    product_id = uuid.uuid4()
    purchase_id = uuid.uuid4()
    order_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    conn_id = uuid.uuid4()
    ws_id = f"ws-c2a-{tag}"
    today = dt.datetime.now(dt.UTC).date()
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(
                    id=uid,
                    email=f"c2a_{tag}@test.local",
                    username=f"c2a_{tag}",
                    display_name="C2A User",
                    password_hash=hash_password("InitialPass1!"),
                    role=UserRole.MEMBER,
                    appearance_settings={"theme": "dark"},
                    privacy_settings={"profile": "private"},
                    security_settings={"mfa": False},
                ),
                User(
                    id=other_uid,
                    email=f"other_{tag}@test.local",
                    username=f"other_{tag}",
                    role=UserRole.MEMBER,
                ),
                User(
                    id=nopw_uid,
                    email=f"nopw_{tag}@test.local",
                    username=f"nopw_{tag}",
                    password_hash=None,
                    role=UserRole.MEMBER,
                ),
                Workspace(id=ws_id, name="C2A Space", owner_id=uid),
                CommunityGroup(id=group_id, name=f"grp_{tag}", owner_id=other_uid),
                Challenge(
                    id=active_cid,
                    group_id=group_id,
                    creator_id=other_uid,
                    title="Active C2A",
                    status=ChallengeStatus.ACTIVE,
                ),
                Challenge(
                    id=inactive_cid,
                    group_id=group_id,
                    creator_id=other_uid,
                    title="Inactive C2A",
                    status=ChallengeStatus.COMPLETED,
                ),
                Product(
                    id=product_id,
                    creator_id=other_uid,
                    name="Test Item",
                    description="Test",
                    price_cents=1000,
                ),
            ]
        )
        await session.flush()
        # Seed personal data across all 14 deleted tables + Purchase + StoreOrder
        session.add_all(
            [
                UserHealthConnection(id=conn_id, user_id=uid, provider=HealthProvider.HEALTH_CONNECT, device_install_id=f"dev-{tag}"),
                HealthRecord(
                    user_id=uid,
                    connection_id=conn_id,
                    external_record_id=f"rec-{tag}",
                    type=HealthRecordType.STEPS,
                    start_time=now,
                    end_time=now,
                    value=1000,
                    unit="steps",
                    source_app="test",
                ),
                NutritionEntry(user_id=uid, input_type=NutritionInputType.TEXT, raw_text="Apple", consumed_at=now),
                WaterIntakeLog(user_id=uid, amount_ml=500, logged_at=now),
                UserNutritionGoal(user_id=uid),
                NutritionDailySummary(user_id=uid, date=today),
                NutritionHealthCorrelation(user_id=uid, nutrition_date=today),
                UserApiKeys(user_id=uid, gemini_api_key="enc"),
                NotificationDispatchLog(
                    user_id=uid,
                    type=NotificationType.DAILY_CHECK_IN_REMINDER,
                    status=NotificationDeliveryStatus.SENT,
                    channel="IN_APP",
                    scheduled_at_utc=now,
                    dedupe_key=f"c2a-{tag}",
                ),
                StoreCartItem(user_id=uid, product_id=product_id, quantity=1),
                WishlistItem(user_id=uid, product_id=product_id),
                AssistantConversation(id=conv_id, user_id=uid, title="Chat"),
                AssistantMessage(conversation_id=conv_id, role=AssistantMessageRole.USER, content="hi"),
                Purchase(
                    id=purchase_id,
                    order_id=purchase_id,
                    buyer_id=uid,
                    product_id=product_id,
                    quantity=1,
                    total_cents=1000,
                    status=PurchaseStatus.PENDING,
                    customer_name="C2A User",
                    customer_email=f"c2a_{tag}@test.local",
                    delivery_address="1 Main St",
                    delivery_city="Austin",
                    delivery_postal_code="78701",
                    delivery_country="US",
                ),
                StoreOrder(
                    id=order_id,
                    user_id=uid,
                    order_number=f"ORD-{tag}",
                    status=StoreOrderStatus.CONFIRMED,
                    subtotal_cents=1000,
                    total_cents=1000,
                    customer_name="C2A User",
                    customer_email=f"c2a_{tag}@test.local",
                    customer_phone="555-0100",
                    shipping_address="1 Main St",
                    city="Austin",
                    state="TX",
                    postal_code="78701",
                    country="US",
                ),
            ]
        )
        await session.commit()

    tok = sign_jwt(str(uid), email=f"c2a_{tag}@test.local", role="MEMBER", secret=SECRET)
    nopw_tok = sign_jwt(str(nopw_uid), email=f"nopw_{tag}@test.local", role="MEMBER", secret=SECRET)
    headers = {"Authorization": f"Bearer {tok}"}

    try:
        async with httpx.AsyncClient(transport=_make_app(), base_url="http://testserver") as client:
            # 1. Challenge join/leave lifecycle
            r_join = await client.post(f"/api/challenges/{active_cid}/join", headers=headers)
            assert r_join.status_code == 200
            assert r_join.json()["participation"]["status"] == "JOINED"
            r_join2 = await client.post(f"/api/challenges/{active_cid}/join", headers=headers)
            assert r_join2.status_code == 200
            r_leave = await client.delete(f"/api/challenges/{active_cid}/join", headers=headers)
            assert r_leave.status_code == 204
            assert r_leave.content == b""
            r_leave2 = await client.delete(f"/api/challenges/{active_cid}/join", headers=headers)
            assert r_leave2.status_code == 204
            r_rejoin = await client.post(f"/api/challenges/{active_cid}/join", headers=headers)
            assert r_rejoin.status_code == 200
            assert r_rejoin.json()["participation"]["status"] == "JOINED"
            assert (await client.post(f"/api/challenges/{inactive_cid}/join", headers=headers)).status_code == 404
            assert (await client.post("/api/challenges/bad-id/join", headers=headers)).status_code == 400
            assert (await client.delete("/api/challenges/bad-id/join", headers=headers)).status_code == 400

            # 2. Check-ins including non-JSON body, valid create, duplicate 409
            r_nonjson = await client.post(
                "/api/check-ins",
                headers={**headers, "Content-Type": "text/plain"},
                content=b"not json",
            )
            assert r_nonjson.status_code == 400
            r_ci = await client.post(
                "/api/check-ins",
                headers=headers,
                json={
                    "mood": "HAPPY",
                    "waterIntakeMl": 1500,
                    "physicalActivity": True,
                    "healthyEating": True,
                    "sleepQuality": False,
                    "mindfulness": True,
                    "consistency": "COMPLETED",
                    "reflection": "  Great  ",
                },
            )
            assert r_ci.status_code == 201
            assert r_ci.json()["item"]["entryDate"].endswith("T00:00:00.000Z")
            r_dup = await client.post(
                "/api/check-ins",
                headers=headers,
                json={
                    "mood": "HAPPY",
                    "waterIntakeMl": 1500,
                    "physicalActivity": True,
                    "healthyEating": True,
                    "sleepQuality": False,
                    "mindfulness": True,
                    "consistency": "COMPLETED",
                },
            )
            assert r_dup.status_code == 409
            assert r_dup.json() == {"error": "You already completed today\u2019s check-in."}
            r_list = await client.get("/api/check-ins", headers=headers)
            assert r_list.status_code == 200
            assert r_list.json()["items"][0]["entryDate"] == today.isoformat()
            assert r_list.json()["weekly"]["checkIns"] == 1

            # 3. User settings GET/PATCH
            r_sget = await client.get("/api/user/settings", headers=headers)
            assert r_sget.status_code == 200
            assert r_sget.json()["notificationSettings"] is None
            assert r_sget.json()["notifications"]["emailNotifications"] is True
            r_sempty = await client.patch("/api/user/settings", headers=headers, json={})
            assert r_sempty.status_code == 200
            assert r_sempty.json()["notifications"] is None
            r_snotif_empty = await client.patch(
                "/api/user/settings",
                headers=headers,
                json={"notifications": []},
            )
            assert r_snotif_empty.status_code == 400
            assert r_snotif_empty.json() == {"error": "Notification preferences must be boolean values."}
            r_snotif_bad = await client.patch(
                "/api/user/settings",
                headers=headers,
                json={"notifications": ["x"]},
            )
            assert r_snotif_bad.status_code == 400
            assert r_snotif_bad.json() == {"error": "Notification preferences must be boolean values."}
            r_sbad = await client.patch(
                "/api/user/settings",
                headers={**headers, "Content-Type": "text/plain"},
                content=b"{bad",
            )
            assert r_sbad.status_code == 400
            r_sbad_json_text = await client.patch(
                "/api/user/settings",
                headers={**headers, "Content-Type": "text/plain"},
                content=b"{}",
            )
            assert r_sbad_json_text.status_code == 400
            assert r_sbad_json_text.json() == {"error": "Settings payload must be an object."}
            r_spatch = await client.patch(
                "/api/user/settings",
                headers=headers,
                json={"notifications": {"pushNotifications": True}},
            )
            assert r_spatch.status_code == 200
            assert r_spatch.json()["notifications"]["pushNotifications"] is True
            r_semail = await client.patch(
                "/api/user/settings",
                headers=headers,
                json={"email": f"other_{tag}@test.local"},
            )
            assert r_semail.status_code == 409

            # 4. Password change + 5/min rate limit (DIVERGENCES #40)
            r_pw_plain = await client.post(
                "/api/user/password",
                headers={**headers, "Content-Type": "text/plain"},
                content=b'{"currentPassword":"InitialPass1!","newPassword":"NewPassword2!"}',
            )
            assert r_pw_plain.status_code == 400
            assert (
                await client.post(
                    "/api/user/password",
                    headers={"Authorization": f"Bearer {nopw_tok}"},
                    json={"currentPassword": "x", "newPassword": "NewPassword1!"},
                )
            ).status_code == 409
            for _ in range(4):
                r_pw = await client.post(
                    "/api/user/password",
                    headers=headers,
                    json={"currentPassword": "InitialPass1!", "newPassword": "InitialPass1!"},
                )
                assert r_pw.status_code == 200
            r_rl = await client.post(
                "/api/user/password",
                headers=headers,
                json={"currentPassword": "InitialPass1!", "newPassword": "NewPassword2!"},
            )
            assert r_rl.status_code == 429
            assert r_rl.json() == {"error": "Rate limit exceeded"}

            # 5. Account deletion
            r_del_plain = await client.post(
                "/api/user/account/delete",
                headers={**headers, "Content-Type": "text/plain"},
                content=b'{"confirmation":"DELETE MY ACCOUNT"}',
            )
            assert r_del_plain.status_code == 400
            assert r_del_plain.json() == {"error": "Type DELETE MY ACCOUNT to confirm account deletion."}
            r_del_bad = await client.post(
                "/api/user/account/delete",
                headers=headers,
                json={"confirmation": "nope"},
            )
            assert r_del_bad.status_code == 400
            r_del = await client.post(
                "/api/user/account/delete",
                headers=headers,
                json={"confirmation": "DELETE MY ACCOUNT"},
            )
            assert r_del.status_code == 200
            assert (await client.get("/api/auth/me", headers=headers)).status_code == 401

        # Verify all 14 deleted tables are empty, PII anonymized, JSONB SQL NULL, Workspace kept
        async with factory() as verify:
            for model in (
                DailyWellnessCheckIn,
                HealthRecord,
                UserHealthConnection,
                NutritionEntry,
                WaterIntakeLog,
                UserNutritionGoal,
                NutritionDailySummary,
                NutritionHealthCorrelation,
                UserApiKeys,
                UserNotificationSettings,
                NotificationDispatchLog,
                StoreCartItem,
                WishlistItem,
                AssistantConversation,
            ):
                col = model.user_id
                rows = (await verify.execute(select(model).where(col == uid))).scalars().all()
                assert rows == [], f"Expected 0 rows left in {model.__tablename__}"
            p = (await verify.execute(select(Purchase).where(Purchase.id == purchase_id))).scalar_one()
            assert p.customer_name is None and p.customer_email is None and p.delivery_address is None
            o = (await verify.execute(select(StoreOrder).where(StoreOrder.id == order_id))).scalar_one()
            assert o.customer_name == "Deleted account" and o.customer_email == f"deleted+{uid}@deleted.steadyai.invalid"
            assert o.customer_phone is None and o.shipping_address == ""
            u = (await verify.execute(select(User).where(User.id == uid))).scalar_one()
            assert u.deactivated_at is not None and u.password_hash is None
            assert u.display_name == "Deleted account" and u.email == f"deleted+{uid}@deleted.steadyai.invalid"
            is_nulls = (
                await verify.execute(
                    text(
                        'SELECT "appearanceSettings" IS NULL, "privacySettings" IS NULL, "securitySettings" IS NULL '
                        'FROM "User" WHERE id = :uid'
                    ),
                    {"uid": uid},
                )
            ).one()
            assert tuple(is_nulls) == (True, True, True)
            ws = (await verify.execute(select(Workspace).where(Workspace.id == ws_id))).scalar_one_or_none()
            assert ws is not None
            # Also confirm scrypt verify_password works on non-deleted password hashes
            assert verify_password("InitialPass1!", hash_password("InitialPass1!"))
            part = (
                await verify.execute(
                    select(ChallengeParticipation).where(
                        ChallengeParticipation.challenge_id == active_cid,
                        ChallengeParticipation.user_id == uid,
                    )
                )
            ).scalar_one()
            assert part.status == ParticipationStatus.JOINED
            # Unused enum lint guard
            assert DailyParticipationStatus.COMPLETED.value == "COMPLETED"
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(StoreOrder).where(StoreOrder.id == order_id))
            await cleanup.execute(delete(Purchase).where(Purchase.id == purchase_id))
            await cleanup.execute(delete(Product).where(Product.id == product_id))
            await cleanup.execute(delete(ChallengeParticipation).where(ChallengeParticipation.user_id == uid))
            await cleanup.execute(delete(Challenge).where(Challenge.id.in_([active_cid, inactive_cid])))
            await cleanup.execute(delete(CommunityGroup).where(CommunityGroup.id == group_id))
            await cleanup.execute(delete(Workspace).where(Workspace.id == ws_id))
            await cleanup.execute(delete(User).where(User.id.in_([uid, other_uid, nopw_uid])))
            await cleanup.commit()
        limiter.reset()
        await dispose_engine()
        get_settings.cache_clear()
