from __future__ import annotations

import asyncio
import datetime as dt
import os
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core import timeutil
from app.core.config import Settings, get_settings
from app.core.db import dispose_engine, get_session_factory
from app.core.rate_limit import limiter
from app.core.security import sign_jwt
from app.main import create_app
from app.models.enums import NotificationDeliveryStatus, NotificationType, UserRole
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.user import User, Workspace
from app.services import reminder_worker
from app.services.notification_adapters import (
    NotificationDispatchResultData,
    NotificationJobData,
    build_supportive_message,
)
from app.services.notifications import (
    daily_dedupe_key,
    handle_reply_notification_event,
    weekly_dedupe_key,
)

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "").strip()
SECRET = "phase7-notifications-test-jwt-secret-0123456789"
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class _RecordingDispatcher:
    """In-memory mock dispatcher with optional per-user failure & async delay."""

    def __init__(
        self,
        *,
        delay_seconds: float = 0.0,
        fail_user_ids: set[str] | None = None,
    ) -> None:
        self.delay_seconds = delay_seconds
        self.fail_user_ids: set[str] = fail_user_ids or set()
        self.calls: list[NotificationJobData] = []
        self._fixed_now: dt.datetime | None = None

    def set_now(self, now_utc: dt.datetime) -> None:
        self._fixed_now = now_utc

    async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.calls.append(job)
        if job.user_id in self.fail_user_ids:
            raise RuntimeError("simulated transport failure secret-do-not-expose")
        now = self._fixed_now or timeutil.utc_now()
        iso_ms = now.astimezone(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return NotificationDispatchResultData(
            job_id=job.job_id,
            user_id=job.user_id,
            type=job.type,
            dispatched_at_utc=iso_ms,
            delivered=True,
            message=build_supportive_message(job.type),
        )


def _make_app() -> httpx.ASGITransport:
    app = create_app(
        Settings(
            APP_ENV="test",
            DATABASE_URL=TEST_DB_URL,
            JWT_SECRET=SECRET,
            ALLOW_DEV_AUTH=False,
        )
    )
    return httpx.ASGITransport(app=app)


def _bearer(uid: uuid.UUID, email: str, ws_id: str, role: str = "MEMBER") -> dict[str, str]:
    token = sign_jwt(
        str(uid),
        email=email,
        role=role,
        workspace_id=ws_id,
        secret=SECRET,
        expires_in_seconds=3600,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_worker_once_due_daily_and_weekly_idempotent_and_unified_dedupe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()
    limiter.reset()

    fixed_now = dt.datetime(2026, 3, 8, 15, 0, tzinfo=dt.UTC)  # Sun 2026-03-08 11:00 EDT
    monkeypatch.setattr(timeutil, "utc_now", lambda: fixed_now)

    tag = uuid.uuid4().hex[:8]
    uid_due = uuid.UUID(f"70000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_not_due = uuid.UUID(f"70000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_optout = uuid.UUID(f"70000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_deact = uuid.UUID(f"70000004-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_api_first = uuid.UUID(f"70000005-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    all_uids = [uid_due, uid_not_due, uid_optout, uid_deact, uid_api_first]
    ws_ids = [f"ws-p7-{i}-{tag}" for i in range(5)]

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid_due, email=f"due_{tag}@test.local", username=f"due_{tag}", role=UserRole.MEMBER),
                    User(id=uid_not_due, email=f"later_{tag}@test.local", username=f"later_{tag}", role=UserRole.MEMBER),
                    User(id=uid_optout, email=f"out_{tag}@test.local", username=f"out_{tag}", role=UserRole.MEMBER),
                    User(
                        id=uid_deact,
                        email=f"deact_{tag}@test.local",
                        username=f"deact_{tag}",
                        role=UserRole.MEMBER,
                        deactivated_at=dt.datetime(2026, 3, 1, 0, 0),
                    ),
                    User(
                        id=uid_api_first,
                        email=f"apifirst_{tag}@test.local",
                        username=f"apifirst_{tag}",
                        role=UserRole.MEMBER,
                    ),
                    Workspace(id=ws_ids[0], name="W0", owner_id=uid_due),
                    Workspace(id=ws_ids[1], name="W1", owner_id=uid_not_due),
                    Workspace(id=ws_ids[2], name="W2", owner_id=uid_optout),
                    Workspace(id=ws_ids[3], name="W3", owner_id=uid_deact),
                    Workspace(id=ws_ids[4], name="W4", owner_id=uid_api_first),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    UserNotificationSettings(
                        user_id=uid_due,
                        daily_check_in_reminder=True,
                        weekly_reflection=True,
                        timezone="America/New_York",
                        daily_reminder_hour_local=9,
                        weekly_reflection_day_local=0,
                        weekly_reflection_hour_local=9,
                    ),
                    UserNotificationSettings(
                        user_id=uid_not_due,
                        daily_check_in_reminder=True,
                        weekly_reflection=False,
                        timezone="America/New_York",
                        daily_reminder_hour_local=22,
                    ),
                    UserNotificationSettings(
                        user_id=uid_optout,
                        daily_check_in_reminder=False,
                        weekly_reflection=False,
                        timezone="UTC",
                    ),
                    UserNotificationSettings(
                        user_id=uid_deact,
                        daily_check_in_reminder=True,
                        weekly_reflection=True,
                        timezone="UTC",
                        daily_reminder_hour_local=0,
                        weekly_reflection_day_local=0,
                        weekly_reflection_hour_local=0,
                    ),
                ]
            )
            await session.commit()

        rec = _RecordingDispatcher()
        rec.set_now(fixed_now)
        # batch_size=2 exercises multi-page keyset scanning
        stats1 = await reminder_worker.run_reminder_tick(factory, dispatcher=rec, batch_size=2, now_utc=fixed_now)
        assert stats1.scanned_users == 2  # uid_optout & uid_deact filtered by query
        assert stats1.sent_daily == 1
        assert stats1.sent_weekly == 1
        assert stats1.skipped_not_due == 1
        assert stats1.skipped_deactivated == 0
        assert stats1.errors == 0
        assert {(c.user_id, c.type) for c in rec.calls} == {
            (str(uid_due), "DAILY_CHECK_IN_REMINDER"),
            (str(uid_due), "WEEKLY_REFLECTION"),
        }

        expected_daily_key = daily_dedupe_key(str(uid_due), dt.date(2026, 3, 8))
        expected_weekly_key = weekly_dedupe_key(str(uid_due), dt.date(2026, 3, 8))
        async with factory() as verify:
            logs = list(
                (
                    await verify.scalars(
                        select(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(all_uids))
                    )
                ).all()
            )
        assert len(logs) == 2
        by_key = {log.dedupe_key: log for log in logs}
        assert set(by_key.keys()) == {expected_daily_key, expected_weekly_key}
        for key_val, row in by_key.items():
            assert row.status == NotificationDeliveryStatus.SENT
            assert row.channel == "IN_APP"
            assert isinstance(row.payload, dict)
            assert row.payload["supportiveTone"] is True
            assert "message" in row.payload
            assert key_val is not None

        # Immediate repeat tick is 100% idempotent
        rec.calls.clear()
        stats2 = await reminder_worker.run_reminder_tick(
            factory,
            dispatcher=rec,
            batch_size=2,
            now_utc=fixed_now + dt.timedelta(minutes=5),
        )
        assert stats2.sent_daily == 0
        assert stats2.sent_weekly == 0
        assert stats2.skipped_dedupe == 2
        assert rec.calls == []

        # Unified dedupe: API dispatchNow on uid_api_first blocks subsequent worker send on same day, and
        # worker send on uid_due prevents double-write when calling POST schedule dispatchNow=True.
        transport = _make_app()
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Worker already sent uid_due's daily reminder -> POST dispatchNow=True reuses it without 2nd row
            res_due_api = await client.post(
                "/api/notifications/daily-check-in/schedule",
                headers=_bearer(uid_due, f"due_{tag}@test.local", ws_ids[0]),
                json={
                    "optIn": {"dailyCheckInReminder": True, "weeklyReflection": True, "communityReplies": False},
                    "schedule": {
                        "timezone": "America/New_York",
                        "dailyReminderHourLocal": 9,
                        "weeklyReflectionDayLocal": 0,
                        "weeklyReflectionHourLocal": 9,
                    },
                    "dispatchNow": True,
                },
            )
            assert res_due_api.status_code == 200
            assert res_due_api.json()["scheduled"] is True
            assert res_due_api.json()["dispatched"]["delivered"] is True

            # API dispatches first for uid_api_first -> subsequent worker tick skips via daily_dedupe_key
            res_first = await client.post(
                "/api/notifications/daily-check-in/schedule",
                headers=_bearer(uid_api_first, f"apifirst_{tag}@test.local", ws_ids[4]),
                json={
                    "optIn": {"dailyCheckInReminder": True, "weeklyReflection": False, "communityReplies": False},
                    "schedule": {
                        "timezone": "America/New_York",
                        "dailyReminderHourLocal": 9,
                        "weeklyReflectionDayLocal": 1,
                        "weeklyReflectionHourLocal": 18,
                    },
                    "dispatchNow": True,
                },
            )
            assert res_first.status_code == 200
            assert res_first.json()["dispatched"]["delivered"] is True

        rec.calls.clear()
        stats3 = await reminder_worker.run_reminder_tick(factory, dispatcher=rec, batch_size=10, now_utc=fixed_now)
        assert stats3.sent_daily == 0
        assert stats3.sent_weekly == 0
        assert stats3.skipped_dedupe == 3  # uid_due daily + uid_due weekly + uid_api_first daily
        assert rec.calls == []

        async with factory() as verify2:
            due_daily_rows = list(
                (
                    await verify2.scalars(
                        select(NotificationDispatchLog).where(
                            NotificationDispatchLog.user_id == uid_due,
                            NotificationDispatchLog.type == NotificationType.DAILY_CHECK_IN_REMINDER,
                        )
                    )
                ).all()
            )
            api_first_rows = list(
                (
                    await verify2.scalars(
                        select(NotificationDispatchLog).where(
                            NotificationDispatchLog.user_id == uid_api_first,
                            NotificationDispatchLog.type == NotificationType.DAILY_CHECK_IN_REMINDER,
                        )
                    )
                ).all()
            )
        assert len(due_daily_rows) == 1
        assert len(api_first_rows) == 1
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(all_uids)))
            await cleanup.execute(delete(UserNotificationSettings).where(UserNotificationSettings.user_id.in_(all_uids)))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_(all_uids)))
            await cleanup.commit()
        limiter.reset()
        await dispose_engine()
        get_settings.cache_clear()


def test_worker_subprocess_cli_once_exits_zero() -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    env = dict(os.environ)
    env["APP_ENV"] = "test"
    env["DATABASE_URL"] = TEST_DB_URL
    env["JWT_SECRET"] = SECRET
    env["ALLOW_DEV_AUTH"] = "false"
    proc = subprocess.run(
        [sys.executable, "-m", "app.worker", "--once", "--batch-size", "10"],
        cwd=str(BACKEND_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, f"worker stderr={proc.stderr}\nstdout={proc.stdout}"
    combined = f"{proc.stdout}\n{proc.stderr}"
    assert "Reminder worker tick completed:" in combined


@pytest.mark.asyncio
async def test_worker_and_reply_concurrency_single_send_guarantee(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()

    fixed_now = dt.datetime(2026, 3, 8, 15, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(timeutil, "utc_now", lambda: fixed_now)

    tag = uuid.uuid4().hex[:8]
    uid_worker = uuid.UUID(f"71000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_actor = uuid.UUID(f"71000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_target = uuid.UUID(f"71000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    all_uids = [uid_worker, uid_actor, uid_target]
    ws_ids = [f"ws-conc-{i}-{tag}" for i in range(3)]

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid_worker, email=f"w_{tag}@test.local", username=f"w_{tag}", role=UserRole.MEMBER),
                    User(id=uid_actor, email=f"a_{tag}@test.local", username=f"a_{tag}", role=UserRole.MEMBER),
                    User(id=uid_target, email=f"t_{tag}@test.local", username=f"t_{tag}", role=UserRole.MEMBER),
                    Workspace(id=ws_ids[0], name="W0", owner_id=uid_worker),
                    Workspace(id=ws_ids[1], name="W1", owner_id=uid_actor),
                    Workspace(id=ws_ids[2], name="W2", owner_id=uid_target),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    UserNotificationSettings(
                        user_id=uid_worker,
                        daily_check_in_reminder=True,
                        weekly_reflection=False,
                        timezone="UTC",
                        daily_reminder_hour_local=9,
                    ),
                    UserNotificationSettings(
                        user_id=uid_target,
                        community_replies=True,
                        community_reply_cooldown_minutes=30,
                        timezone="UTC",
                    ),
                ]
            )
            await session.commit()

        # 1. Two concurrent worker ticks on the same due user -> strictly 1 send via User FOR UPDATE + ON CONFLICT
        rec_worker = _RecordingDispatcher(delay_seconds=0.02)
        rec_worker.set_now(fixed_now)
        res_a, res_b = await asyncio.gather(
            reminder_worker.run_reminder_tick(factory, dispatcher=rec_worker, now_utc=fixed_now),
            reminder_worker.run_reminder_tick(factory, dispatcher=rec_worker, now_utc=fixed_now),
        )
        assert res_a.sent_daily + res_b.sent_daily == 1
        assert res_a.skipped_dedupe + res_b.skipped_dedupe == 1
        assert len(rec_worker.calls) == 1

        # 2. Three concurrent community reply events for same target -> strictly 1 SENT + 2 SKIPPED (cooldown)
        rec_reply = _RecordingDispatcher(delay_seconds=0.02)
        rec_reply.set_now(fixed_now)

        async def _send_reply() -> dict[str, Any]:
            async with factory() as s:
                return await handle_reply_notification_event(
                    s,
                    authenticated_user_id=str(uid_actor),
                    raw_body={
                        "targetUserId": str(uid_target),
                        "replyCount": 1,
                        "occurredAtUtc": "2026-03-08T15:00:00.000Z",
                    },
                    dispatcher=rec_reply,
                )

        reply_results = await asyncio.gather(_send_reply(), _send_reply(), _send_reply())
        notified_flags = [bool(r["notified"]) for r in reply_results]
        assert notified_flags.count(True) == 1
        assert notified_flags.count(False) == 2
        assert len(rec_reply.calls) == 1

        async with factory() as verify:
            reply_rows = list(
                (
                    await verify.scalars(
                        select(NotificationDispatchLog).where(NotificationDispatchLog.user_id == uid_target)
                    )
                ).all()
            )
        statuses = [r.status for r in reply_rows]
        assert statuses.count(NotificationDeliveryStatus.SENT) == 1
        assert statuses.count(NotificationDeliveryStatus.SKIPPED) == 2
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(all_uids)))
            await cleanup.execute(delete(UserNotificationSettings).where(UserNotificationSettings.user_id.in_(all_uids)))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_(all_uids)))
            await cleanup.commit()
        await dispose_engine()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_worker_per_user_fault_isolation_and_failed_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()

    fixed_now = dt.datetime(2026, 3, 8, 15, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(timeutil, "utc_now", lambda: fixed_now)

    tag = uuid.uuid4().hex[:8]
    uid_fail = uuid.UUID(f"72000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_ok = uuid.UUID(f"72000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_crash = uuid.UUID(f"72000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    all_uids = [uid_fail, uid_ok, uid_crash]
    ws_ids = [f"ws-iso-{i}-{tag}" for i in range(3)]

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid_fail, email=f"f_{tag}@test.local", username=f"f_{tag}", role=UserRole.MEMBER),
                    User(id=uid_ok, email=f"ok_{tag}@test.local", username=f"ok_{tag}", role=UserRole.MEMBER),
                    User(id=uid_crash, email=f"cr_{tag}@test.local", username=f"cr_{tag}", role=UserRole.MEMBER),
                    Workspace(id=ws_ids[0], name="W0", owner_id=uid_fail),
                    Workspace(id=ws_ids[1], name="W1", owner_id=uid_ok),
                    Workspace(id=ws_ids[2], name="W2", owner_id=uid_crash),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    UserNotificationSettings(
                        user_id=uid,
                        daily_check_in_reminder=True,
                        weekly_reflection=False,
                        timezone="UTC",
                        daily_reminder_hour_local=9,
                    )
                    for uid in all_uids
                ]
            )
            await session.commit()

        # 1. Unexpected unhandled exception for uid_crash + delivery error for uid_fail -> uid_ok STILL SENT
        real_process = reminder_worker._process_single_user

        async def _crashing_process(session: Any, *, user_uuid: uuid.UUID, **kwargs: Any) -> dict[str, int]:
            if user_uuid == uid_crash:
                raise RuntimeError("boom isolated")
            return await real_process(session, user_uuid=user_uuid, **kwargs)

        monkeypatch.setattr(reminder_worker, "_process_single_user", _crashing_process)
        disp1 = _RecordingDispatcher(fail_user_ids={str(uid_fail)})
        disp1.set_now(fixed_now)
        stats1 = await reminder_worker.run_reminder_tick(factory, dispatcher=disp1, now_utc=fixed_now)
        assert stats1.errors == 1
        assert stats1.failed == 1
        assert stats1.sent_daily == 1

        # Confirm FAILED row has dedupe_key=None so retry is unblocked
        async with factory() as verify1:
            fail_logs = list(
                (
                    await verify1.scalars(
                        select(NotificationDispatchLog).where(NotificationDispatchLog.user_id == uid_fail)
                    )
                ).all()
            )
            assert len(fail_logs) == 1
            assert fail_logs[0].status == NotificationDeliveryStatus.FAILED
            assert fail_logs[0].dedupe_key is None
            assert fail_logs[0].reason == "Delivery error: RuntimeError"

        # 2. Next tick with recovered dispatcher and restored _process_single_user retries uid_fail & uid_crash
        monkeypatch.setattr(reminder_worker, "_process_single_user", real_process)
        disp2 = _RecordingDispatcher()
        disp2.set_now(fixed_now)
        stats2 = await reminder_worker.run_reminder_tick(factory, dispatcher=disp2, now_utc=fixed_now)
        assert stats2.sent_daily == 2
        assert stats2.skipped_dedupe == 1
        assert stats2.errors == 0
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(all_uids)))
            await cleanup.execute(delete(UserNotificationSettings).where(UserNotificationSettings.user_id.in_(all_uids)))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_(all_uids)))
            await cleanup.commit()
        await dispose_engine()
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_notification_http_routes_full_coverage_validation_and_caps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not TEST_DB_URL:
        pytest.fail("TEST_DATABASE_URL is not set")
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DATABASE_URL", TEST_DB_URL)
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.setenv("ALLOW_DEV_AUTH", "false")
    get_settings.cache_clear()
    await dispose_engine()
    limiter.reset()

    fixed_now = dt.datetime(2026, 3, 8, 15, 0, tzinfo=dt.UTC)
    monkeypatch.setattr(timeutil, "utc_now", lambda: fixed_now)

    tag = uuid.uuid4().hex[:8]
    uid1 = uuid.UUID(f"73000001-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid2 = uuid.UUID(f"73000002-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_deact = uuid.UUID(f"73000003-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    uid_optedout = uuid.UUID(f"73000004-{tag[:4]}-4000-8000-{tag.ljust(12, '0')}")
    all_uids = [uid1, uid2, uid_deact, uid_optedout]
    ws_ids = [f"ws-http-{i}-{tag}" for i in range(4)]

    factory = get_session_factory()
    try:
        async with factory() as session:
            session.add_all(
                [
                    User(id=uid1, email=f"u1_{tag}@test.local", username=f"u1_{tag}", role=UserRole.MEMBER),
                    User(id=uid2, email=f"u2_{tag}@test.local", username=f"u2_{tag}", role=UserRole.MEMBER),
                    User(
                        id=uid_deact,
                        email=f"ud_{tag}@test.local",
                        username=f"ud_{tag}",
                        role=UserRole.MEMBER,
                        deactivated_at=dt.datetime(2026, 3, 1, 0, 0),
                    ),
                    User(id=uid_optedout, email=f"uo_{tag}@test.local", username=f"uo_{tag}", role=UserRole.MEMBER),
                    Workspace(id=ws_ids[0], name="W0", owner_id=uid1),
                    Workspace(id=ws_ids[1], name="W1", owner_id=uid2),
                    Workspace(id=ws_ids[2], name="W2", owner_id=uid_deact),
                    Workspace(id=ws_ids[3], name="W3", owner_id=uid_optedout),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    UserNotificationSettings(
                        user_id=uid2,
                        community_replies=True,
                        community_reply_cooldown_minutes=1,
                        timezone="UTC",
                    ),
                    UserNotificationSettings(
                        user_id=uid_optedout,
                        community_replies=False,
                        timezone="UTC",
                    ),
                ]
            )
            # Pre-seed 2 SENT reply notifications within the last hour (older than 1m cooldown) for uid2
            for idx, mins_ago in enumerate((45, 20)):
                ts = (fixed_now - dt.timedelta(minutes=mins_ago)).replace(tzinfo=None)
                session.add(
                    NotificationDispatchLog(
                        user_id=uid2,
                        type=NotificationType.COMMUNITY_REPLIES,
                        status=NotificationDeliveryStatus.SENT,
                        channel="IN_APP",
                        scheduled_at_utc=ts,
                        dispatched_at_utc=ts,
                        dedupe_key=f"seed-hist-{tag}-{idx}",
                    )
                )
            await session.commit()

        h1 = _bearer(uid1, f"u1_{tag}@test.local", ws_ids[0])
        h_deact = _bearer(uid_deact, f"ud_{tag}@test.local", ws_ids[2])
        transport = _make_app()
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            # Auth checks
            assert (await client.get("/api/notifications")).status_code == 401
            assert (await client.get("/api/notifications", headers=h_deact)).status_code == 401
            assert (await client.post("/api/notifications/daily-check-in/schedule", json={})).status_code == 401
            assert (await client.post("/api/notifications/replies/event", json={})).status_code == 401

            # Empty inbox
            r_empty = await client.get("/api/notifications", headers=h1)
            assert r_empty.status_code == 200
            assert r_empty.json() == {"total": 0, "notifications": []}

            # text/plain parity on both POST routes
            r_txt1 = await client.post(
                "/api/notifications/daily-check-in/schedule",
                headers={**h1, "Content-Type": "text/plain"},
                content="hello",
            )
            assert r_txt1.status_code == 400
            assert r_txt1.json() == {"error": "optIn and schedule are required"}

            r_txt2 = await client.post(
                "/api/notifications/replies/event",
                headers={**h1, "Content-Type": "text/plain"},
                content="hello",
            )
            assert r_txt2.status_code == 400
            assert r_txt2.json() == {"error": "targetUserId is required"}

            # Schedule validation errors must NOT write settings row before rejecting
            bad_schedule_cases = [
                {"optIn": [], "schedule": {"timezone": "UTC", "dailyReminderHourLocal": 9, "weeklyReflectionDayLocal": 1, "weeklyReflectionHourLocal": 18}},
                {
                    "optIn": {"dailyCheckInReminder": False, "weeklyReflection": False, "communityReplies": False},
                    "schedule": {"timezone": "Invalid/Zone", "dailyReminderHourLocal": 99, "weeklyReflectionDayLocal": 9, "weeklyReflectionHourLocal": -1},
                },
                {
                    "userId": str(uid2),
                    "optIn": {"dailyCheckInReminder": True, "weeklyReflection": False, "communityReplies": False},
                    "schedule": {"timezone": "UTC", "dailyReminderHourLocal": 9, "weeklyReflectionDayLocal": 1, "weeklyReflectionHourLocal": 18},
                },
            ]
            for idx, bad_case in enumerate(bad_schedule_cases):
                r_bad = await client.post("/api/notifications/daily-check-in/schedule", headers=h1, json=bad_case)
                expected_code = 403 if idx == 2 else 400
                assert r_bad.status_code == expected_code

            async with factory() as verify_no_dirty:
                dirty_row = await verify_no_dirty.scalar(
                    select(UserNotificationSettings).where(UserNotificationSettings.user_id == uid1)
                )
                assert dirty_row is None

            # Schedule opt-out -> 200 scheduled=False
            r_optout = await client.post(
                "/api/notifications/daily-check-in/schedule",
                headers=h1,
                json={
                    "optIn": {"dailyCheckInReminder": False, "weeklyReflection": True, "communityReplies": False},
                    "schedule": {"timezone": "UTC", "dailyReminderHourLocal": 9, "weeklyReflectionDayLocal": 1, "weeklyReflectionHourLocal": 18},
                },
            )
            assert r_optout.status_code == 200
            assert r_optout.json()["scheduled"] is False

            # Replies validation, deactivated target, opted-out target, self-reply
            assert (
                await client.post("/api/notifications/replies/event", headers=h1, json={"targetUserId": "not-a-uuid"})
            ).status_code == 400
            assert (
                await client.post(
                    "/api/notifications/replies/event",
                    headers=h1,
                    json={"targetUserId": str(uuid.uuid4())},
                )
            ).status_code == 404
            assert (
                await client.post(
                    "/api/notifications/replies/event",
                    headers=h1,
                    json={"actorUserId": str(uid2), "targetUserId": str(uid1)},
                )
            ).status_code == 403

            r_deact_target = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid_deact)},
            )
            assert r_deact_target.status_code == 200
            assert r_deact_target.json() == {"notified": False, "reason": "Target user account is deactivated"}

            r_self = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid1)},
            )
            assert r_self.status_code == 200
            assert r_self.json() == {"notified": False, "reason": "Self-replies do not trigger notifications"}

            r_target_optout = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid_optedout)},
            )
            assert r_target_optout.status_code == 200
            assert r_target_optout.json()["notified"] is False

            # 3rd hourly reply succeeds (2 pre-seeded + 1 now = 3) -> then advance clock past cooldown -> 4th hits 3/hr cap!
            r_rep3 = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid2), "replyCount": 2},
            )
            assert r_rep3.status_code == 200
            assert r_rep3.json()["notified"] is True

            # Immediate duplicate inside 1m cooldown hits cooldown first
            r_cooldown = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid2)},
            )
            assert r_cooldown.status_code == 200
            assert r_cooldown.json() == {"notified": False, "reason": "Cooldown active to prevent spam"}

            # Advance clock 2 minutes (past 1m cooldown, still within 60m window of all 3 SENT rows) -> hourly cap!
            later_now = fixed_now + dt.timedelta(minutes=2)
            monkeypatch.setattr(timeutil, "utc_now", lambda: later_now)
            r_cap = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid2)},
            )
            assert r_cap.status_code == 200
            assert r_cap.json() == {"notified": False, "reason": "Hourly notification limit reached for target user"}

            # Frozen clock: backdate uid2's SENT logs beyond 1h/cooldown, then fire twice at exact same frozen ms.
            # Python appends a hex suffix to dedupeKey so identical timestamps never collide (unlike Node Date.now()).
            async with factory() as backdate:
                await backdate.execute(
                    update(NotificationDispatchLog)
                    .where(NotificationDispatchLog.user_id == uid2)
                    .values(dispatched_at_utc=(later_now - dt.timedelta(hours=2)).replace(tzinfo=None))
                )
                await backdate.commit()
            r_f1 = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid2)},
            )
            assert r_f1.status_code == 200 and r_f1.json()["notified"] is True
            async with factory() as backdate2:
                await backdate2.execute(
                    update(NotificationDispatchLog)
                    .where(NotificationDispatchLog.user_id == uid2)
                    .values(dispatched_at_utc=(later_now - dt.timedelta(hours=2)).replace(tzinfo=None))
                )
                await backdate2.commit()
            r_f2 = await client.post(
                "/api/notifications/replies/event",
                headers=h1,
                json={"targetUserId": str(uid2)},
            )
            assert r_f2.status_code == 200 and r_f2.json()["notified"] is True
            async with factory() as verify_keys:
                frozen_keys = [
                    k
                    for k in (
                        await verify_keys.scalars(
                            select(NotificationDispatchLog.dedupe_key).where(
                                NotificationDispatchLog.user_id == uid2,
                                NotificationDispatchLog.dedupe_key.is_not(None),
                            )
                        )
                    ).all()
                    if str(k).startswith("COMMUNITY_REPLIES:")
                ]
            assert len(frozen_keys) >= 3
            assert len(set(frozen_keys)) == len(frozen_keys)

            # Inbox now reflects uid1's SKIPPED log (and uid2's SENT/SKIPPED logs cleanly)
            r_inbox1 = await client.get("/api/notifications", headers=h1)
            assert r_inbox1.status_code == 200
            assert r_inbox1.json()["total"] == 1
            assert r_inbox1.json()["notifications"][0]["status"] == "SKIPPED"
    finally:
        async with factory() as cleanup:
            await cleanup.execute(delete(NotificationDispatchLog).where(NotificationDispatchLog.user_id.in_(all_uids)))
            await cleanup.execute(delete(UserNotificationSettings).where(UserNotificationSettings.user_id.in_(all_uids)))
            await cleanup.execute(delete(Workspace).where(Workspace.id.in_(ws_ids)))
            await cleanup.execute(delete(User).where(User.id.in_(all_uids)))
            await cleanup.commit()
        limiter.reset()
        await dispose_engine()
        get_settings.cache_clear()
