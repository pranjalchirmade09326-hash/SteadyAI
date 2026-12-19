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
from app.models.enums import UserRole
from app.models.health import HealthRecord, HealthSyncBatch, UserHealthConnection
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-health-secret-0123456789012345"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def health_db_env() -> AsyncIterator[None]:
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
        conn_ids = list(
            (
                await session.scalars(
                    select(UserHealthConnection.id).where(UserHealthConnection.user_id.in_(user_ids))
                )
            ).all()
        )
        await session.execute(delete(HealthRecord).where(HealthRecord.user_id.in_(user_ids)))
        if conn_ids:
            await session.execute(delete(HealthSyncBatch).where(HealthSyncBatch.connection_id.in_(conn_ids)))
            await session.execute(delete(UserHealthConnection).where(UserHealthConnection.id.in_(conn_ids)))
        await session.execute(delete(User).where(User.id.in_(user_ids)))
        await session.commit()


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping health DB tests")
async def test_health_connect_summary_f28_upsert_and_vitals_rounding(health_db_env: None) -> None:
    del health_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    spoof_id = uuid.uuid4()
    today_iso = utc_now().date().isoformat()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=user_id, email=f"hc1-{tag}@example.com", username=f"hc1_{tag}", display_name="HC One"),
                User(id=spoof_id, email=f"hc2-{tag}@example.com", username=f"hc2_{tag}", display_name="HC Two"),
            ]
        )
        await session.commit()

    token = sign_jwt(str(user_id), email=f"hc1-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # Unauthenticated connect/summary rejected
            unauth = await client.post(
                "/api/health/connect/summary",
                json={"date": today_iso, "steps": 1000, "activityMinutes": 10},
            )
            assert unauth.status_code == 401

            # F28: legacy Android APK sends body userId; must succeed for authenticated JWT user (never 400, never write to spoofed user)
            first = await client.post(
                "/api/health/connect/summary",
                json={"userId": str(spoof_id), "date": today_iso, "steps": 4100.8, "activityMinutes": 25},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert first.status_code == 200
            assert first.json()["summary"] == {"steps": 4100, "activityMinutes": 25}

            # Same day update upserts instead of creating duplicates
            second = await client.post(
                "/api/health/connect/summary",
                json={"date": today_iso, "steps": 5200, "activityMinutes": 35},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert second.status_code == 200
            assert second.json()["connectionId"] == first.json()["connectionId"]

            # Negative values rejected
            neg = await client.post(
                "/api/health/connect/summary",
                json={"date": today_iso, "steps": -5, "activityMinutes": 10},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert neg.status_code == 400

            vitals = await client.get("/api/health/vitals-summary", headers={"Authorization": f"Bearer {token}"})
            assert vitals.status_code == 200
            vdata = vitals.json()
            assert vdata["steps"]["total"] == 5200
            assert vdata["activityMinutes"] == {"total": 35, "entries": 1}
            assert vdata["totalRecords"] == 2

            # Spoofed user has zero records
            async with factory() as session:
                spoof_recs = list(
                    (await session.scalars(select(HealthRecord).where(HealthRecord.user_id == spoof_id))).all()
                )
                assert spoof_recs == []
    finally:
        await _cleanup_users([user_id, spoof_id])
