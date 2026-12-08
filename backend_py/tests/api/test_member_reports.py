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
from app.core.timeutil import utc_now
from app.main import create_app
from app.models.enums import NotificationDeliveryStatus, NotificationType, UserRole
from app.models.notification import NotificationDispatchLog
from app.models.nutrition import NutritionDailySummary, WaterIntakeLog
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-member-reports-secret-012345678"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def member_reports_db_env() -> AsyncIterator[None]:
    if not TEST_DB_URL:
        yield
        return

    old_app_env = os.environ.get("APP_ENV")
    old_db_url = os.environ.get("DATABASE_URL")
    old_jwt = os.environ.get("JWT_SECRET")
    os.environ["APP_ENV"] = "test"
    os.environ["DATABASE_URL"] = TEST_DB_URL
    os.environ["JWT_SECRET"] = TEST_JWT_SECRET
    get_settings.cache_clear()
    await dispose_engine()

    try:
        yield
    finally:
        await dispose_engine()
        for key, prev in (("APP_ENV", old_app_env), ("DATABASE_URL", old_db_url), ("JWT_SECRET", old_jwt)):
            if prev is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = prev
        get_settings.cache_clear()


def _make_app() -> Any:
    return create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    factory = get_session_factory()
    async with factory() as session:
        await session.execute(delete(WaterIntakeLog).where(WaterIntakeLog.user_id.in_(user_ids)))
        await session.execute(delete(NutritionDailySummary).where(NutritionDailySummary.user_id.in_(user_ids)))
        await session.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(user_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping member/reports DB tests")
async def test_member_dashboard_q6_defaults_water_coach_feedback_and_reports_clamping(
    member_reports_db_env: None,
) -> None:
    del member_reports_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    now = utc_now()

    factory = get_session_factory()
    async with factory() as session:
        session.add(
            User(id=user_id, email=f"mr-{tag}@example.com", username=f"mr_{tag}", display_name="Member Report")
        )
        await session.flush()
        # Both enum COACH_FEEDBACK and legacy payload.type COACH_FEEDBACK notifications should be returned
        session.add_all(
            [
                NotificationDispatchLog(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    type=NotificationType.COACH_FEEDBACK,
                    status=NotificationDeliveryStatus.SENT,
                    channel="IN_APP",
                    scheduled_at_utc=now,
                    dispatched_at_utc=now,
                    dedupe_key=f"cf-enum-{tag}",
                    payload={"category": "FORM_CHECK", "message": "Enum note"},
                ),
                NotificationDispatchLog(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    type=NotificationType.COMMUNITY_REPLIES,
                    status=NotificationDeliveryStatus.SENT,
                    channel="IN_APP",
                    scheduled_at_utc=now,
                    dispatched_at_utc=now,
                    dedupe_key=f"cf-legacy-{tag}",
                    payload={"type": "COACH_FEEDBACK", "category": "WEEKLY_CHECKIN", "message": "Legacy note"},
                ),
            ]
        )
        await session.commit()

    token = sign_jwt(str(user_id), email=f"mr-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            dash = await client.get("/api/member/dashboard", headers={"Authorization": f"Bearer {token}"})
            assert dash.status_code == 200
            djson = dash.json()
            # Q6 dashboard defaults when UserNutritionGoal is absent
            assert djson["nutrition"]["targetCalories"] == 2200
            assert djson["nutrition"]["targetWaterMl"] == 3000
            assert djson["checkInStatus"]["todayStatus"] == "PENDING"
            assert {item["coachReply"] for item in djson["coachFeedback"]} == {"Enum note", "Legacy note"}

            bad_water = await client.post(
                "/api/member/water",
                json={"amountMl": 0},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert bad_water.status_code == 400

            w1 = await client.post(
                "/api/member/water",
                json={"amountMl": 250},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert w1.status_code == 201
            assert w1.json()["totalTodayWaterMl"] == 250

            w2 = await client.post(
                "/api/member/water",
                json={"amountMl": 500},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert w2.status_code == 201
            assert w2.json()["totalTodayWaterMl"] == 750

            async with factory() as session:
                summary = await session.scalar(
                    select(NutritionDailySummary).where(NutritionDailySummary.user_id == user_id)
                )
                assert summary is not None
                assert summary.water_ml == 750

            fb = await client.get("/api/member/coach-feedback", headers={"Authorization": f"Bearer {token}"})
            assert fb.status_code == 200
            assert len(fb.json()["notifications"]) == 2

            # Reports overview clamps days to 1..30
            rep = await client.get("/api/reports/overview?days=99", headers={"Authorization": f"Bearer {token}"})
            assert rep.status_code == 200
            rjson = rep.json()
            assert rjson["period"]["days"] == 30
            assert rjson["trends"]["days"] == 30
            assert len(rjson["trends"]["calories"]) == 30
    finally:
        await _cleanup_users([user_id])
