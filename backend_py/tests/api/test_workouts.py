from __future__ import annotations

import os
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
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
from app.models.enums import HealthConnectionStatus, HealthProvider, HealthRecordType, SyncBatchStatus, UserRole
from app.models.health import HealthRecord, HealthSyncBatch, UserHealthConnection
from app.models.user import User

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
TEST_JWT_SECRET = "phase4-workouts-secret-01234567890123"


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def workouts_db_env() -> AsyncIterator[None]:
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
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping workouts DB tests")
async def test_workouts_preferences_dedup_rbac_and_f21_streak(workouts_db_env: None) -> None:
    del workouts_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()
    other_id = uuid.uuid4()
    now = utc_now()

    factory = get_session_factory()
    async with factory() as session:
        session.add_all(
            [
                User(id=user_id, email=f"wo1-{tag}@example.com", username=f"wo1_{tag}", display_name="Workout One"),
                User(id=other_id, email=f"wo2-{tag}@example.com", username=f"wo2_{tag}", display_name="Workout Two"),
            ]
        )
        await session.flush()

        conn = UserHealthConnection(
            id=uuid.uuid4(),
            user_id=user_id,
            provider=HealthProvider.HEALTH_CONNECT,
            status=HealthConnectionStatus.ACTIVE,
            device_install_id="steadyai-workout-widget",
            last_synced_at=now,
        )
        session.add(conn)
        await session.flush()
        batch = HealthSyncBatch(connection_id=conn.id, status=SyncBatchStatus.COMPLETED, records_received=3)
        session.add(batch)
        await session.flush()
        # Seed 2-day streak ending yesterday + 1 gap earlier day (4 days ago)
        for idx, days_ago in enumerate((1, 2, 4), start=1):
            st = now - timedelta(days=days_ago)
            session.add(
                HealthRecord(
                    id=uuid.uuid4(),
                    user_id=user_id,
                    connection_id=conn.id,
                    sync_batch_id=batch.id,
                    external_record_id=f"workout-session:hist-{idx}",
                    type=HealthRecordType.WORKOUT,
                    start_time=st,
                    end_time=st + timedelta(minutes=25),
                    value=25,
                    unit="minute",
                    source_app="steadyai-workout-widget",
                    metadata_json={
                        "metric": "workout_session",
                        "summaryOnly": True,
                        "totalDurationMinutes": 25,
                        "completedExercises": 4,
                        "totalExercises": 4,
                        "feedback": "JUST_RIGHT",
                    },
                )
            )
        await session.commit()

    token = sign_jwt(str(user_id), email=f"wo1-{tag}@example.com", role=UserRole.MEMBER.value, secret=TEST_JWT_SECRET)
    app = _make_app()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            # F21 streak: yesterday + day before (with gap at 3 days ago) => streak 2
            hist = await client.get("/api/workouts/history?windowDays=14", headers={"Authorization": f"Bearer {token}"})
            assert hist.status_code == 200
            hdata = hist.json()
            assert hdata["sessions"] == 3
            assert hdata["streakDays"] == 2
            assert hdata["avgCompletionRate"] == 1

            # Preferences clamp 5..90
            pref_low = await client.post(
                "/api/workouts/preferences",
                json={"preferredDurationMinutes": 2, "preferredImpact": "HIGH", "equipment": "GYM"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert pref_low.status_code == 200
            assert pref_low.json()["preferredDurationMinutes"] == 5

            pref_high = await client.post(
                "/api/workouts/preferences",
                json={"preferredDurationMinutes": 180, "preferredImpact": "LOW", "equipment": "HOME"},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert pref_high.status_code == 200
            assert pref_high.json()["preferredDurationMinutes"] == 90

            # POST /api/workouts forbids different userId
            forbid = await client.post(
                "/api/workouts",
                json={"userId": str(other_id), "totalDurationMinutes": 20},
                headers={"Authorization": f"Bearer {token}"},
            )
            assert forbid.status_code == 403
            assert forbid.json() == {"error": "Forbidden", "message": "Cannot log workout for another user"}

            # POST /api/workouts/session-summary ignores spoofed userId and deduplicates repeat calls
            first = await client.post(
                "/api/workouts/session-summary",
                json={
                    "userId": str(other_id),
                    "sessionId": "dedup-check-1",
                    "totalDurationMinutes": 22,
                    "completedExercises": 5,
                    "totalExercises": 5,
                    "feedback": "JUST_RIGHT",
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert first.status_code == 200
            first_json = first.json()
            assert "deduplicated" not in first_json

            second = await client.post(
                "/api/workouts/session-summary",
                json={
                    "sessionId": "dedup-check-1",
                    "totalDurationMinutes": 22,
                    "completedExercises": 5,
                    "totalExercises": 5,
                    "feedback": "JUST_RIGHT",
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert second.status_code == 200
            second_json = second.json()
            assert second_json["deduplicated"] is True
            assert second_json["recordId"] == first_json["recordId"]
    finally:
        await _cleanup_users([user_id, other_id])


@pytest.mark.asyncio
async def test_exercise_media_requires_authentication() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            APP_ENV="test",
            DATABASE_URL="postgresql://u:p@localhost:5432/unused",
            JWT_SECRET=TEST_JWT_SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
        resp = await client.get("/api/workouts/exercise-media")
    assert resp.status_code == 401
    assert resp.json() == {"error": "Missing Bearer token"}


@pytest.mark.asyncio(loop_scope="module")
@pytest.mark.skipif(not TEST_DB_URL, reason="TEST_DATABASE_URL is not set; skipping workouts DB tests")
async def test_workouts_rpe_types_arbitrary_feedback_and_default_source_app(workouts_db_env: None) -> None:
    del workouts_db_env
    tag = uuid.uuid4().hex[:8]
    user_id = uuid.uuid4()

    factory = get_session_factory()
    async with factory() as session:
        session.add(
            User(id=user_id, email=f"rpe-{tag}@example.com", username=f"rpe_{tag}", display_name="RPE Tester")
        )
        await session.commit()

    try:
        app = _make_app()
        token = sign_jwt(str(user_id), email=f"rpe-{tag}@example.com", role="MEMBER", secret=TEST_JWT_SECRET)
        cases: list[tuple[str, dict[str, Any], int | float | str | None, str | None]] = [
            (f"rpe-str-easy-{tag}", {"rpeRating": "Too Easy", "feedback": "TOO_EASY"}, "Too Easy", "TOO_EASY"),
            (f"rpe-str-right-{tag}", {"rpeRating": "Just Right", "feedback": "JUST_RIGHT"}, "Just Right", "JUST_RIGHT"),
            (f"rpe-str-hard-{tag}", {"rpeRating": "Too Hard", "feedback": "TOO_HARD"}, "Too Hard", "TOO_HARD"),
            (f"rpe-int-7-{tag}", {"rpeRating": 7, "feedback": "Felt Steady Custom"}, 7, "Felt Steady Custom"),
            (f"rpe-null-{tag}", {"rpeRating": None}, None, None),
            (f"rpe-absent-{tag}", {}, None, None),
        ]

        recorded_ids: dict[str, uuid.UUID] = {}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as client:
            for sid, extra, _exp_rpe, _exp_fb in cases:
                body: dict[str, Any] = {
                    "sessionId": sid,
                    "totalDurationMinutes": 20,
                    "completedExercises": 3,
                    "totalExercises": 3,
                    **extra,
                }
                resp = await client.post("/api/workouts", json=body, headers={"Authorization": f"Bearer {token}"})
                assert resp.status_code == 200, resp.text
                recorded_ids[sid] = uuid.UUID(resp.json()["recordId"])

            ss_resp = await client.post(
                "/api/workouts/session-summary",
                json={
                    "sessionId": f"ss-rpe-{tag}",
                    "totalDurationMinutes": 18,
                    "completedExercises": 2,
                    "totalExercises": 2,
                    "feedback": "Unvalidated Runtime String",
                    "rpeRating": "Just Right",
                },
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ss_resp.status_code == 200, ss_resp.text
            ss_record_id = uuid.UUID(ss_resp.json()["recordId"])

            today_resp = await client.get("/api/workouts/today", headers={"Authorization": f"Bearer {token}"})
            assert today_resp.status_code == 200
            by_sid = {w["sessionId"]: w for w in today_resp.json()["workouts"]}
            for sid, _extra, exp_rpe, exp_fb in cases:
                assert sid in by_sid
                assert by_sid[sid]["rpeRating"] == exp_rpe
                assert type(by_sid[sid]["rpeRating"]) is type(exp_rpe)
                assert by_sid[sid]["feedback"] == exp_fb

            assert by_sid[f"ss-rpe-{tag}"]["feedback"] == "Unvalidated Runtime String"
            assert by_sid[f"ss-rpe-{tag}"]["rpeRating"] == "Just Right"

        async with factory() as verify_session:
            api_rec = await verify_session.scalar(
                select(HealthRecord).where(HealthRecord.id == recorded_ids[f"rpe-absent-{tag}"])
            )
            ss_rec = await verify_session.scalar(select(HealthRecord).where(HealthRecord.id == ss_record_id))
            assert api_rec is not None and api_rec.source_app == "steadyai-workout-api"
            assert ss_rec is not None and ss_rec.source_app == "steadyai-workout-widget"
    finally:
        await _cleanup_users([user_id])
