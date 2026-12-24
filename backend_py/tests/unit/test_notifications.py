from __future__ import annotations

import asyncio
import datetime as dt
import logging
import signal
from typing import Any

import pytest

from app import worker as worker_mod
from app.core.errors import AppError
from app.services.notification_adapters import (
    ConsoleNotificationDispatcher,
    InAppNotificationDispatcher,
    NotificationDispatchResultData,
    NotificationJobData,
    build_supportive_message,
    safe_dispatch,
)
from app.services.notifications import (
    NotificationOptIn,
    NotificationProfile,
    NotificationSchedulePref,
    NotificationSchedulerService,
    _validate_opt_in_and_schedule,
    daily_dedupe_key,
    is_valid_timezone,
    next_daily_utc,
    next_weekly_utc,
    node_weekday,
    resolve_zoneinfo,
    weekly_dedupe_key,
)
from app.services.reminder_worker import WorkerTickStats, format_tick_summary


def test_timezone_validation_and_safe_fallback_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    assert is_valid_timezone("UTC") is True
    assert is_valid_timezone("America/New_York") is True
    assert is_valid_timezone("Asia/Kolkata") is True
    assert is_valid_timezone("  Europe/London  ") is True

    assert is_valid_timezone("") is False
    assert is_valid_timezone("   ") is False
    assert is_valid_timezone("Invalid/Zone") is False
    assert is_valid_timezone("Mars/Olympus_Mons") is False

    tz_ok, name_ok, fell_back_ok = resolve_zoneinfo("  Asia/Kolkata ")
    assert str(tz_ok) == "Asia/Kolkata"
    assert name_ok == "Asia/Kolkata"
    assert fell_back_ok is False

    with caplog.at_level(logging.WARNING, logger="app.services.notifications"):
        for bad_tz in ("Invalid/Zone", "", "   ", None):
            tz_fb, name_fb, fell_back = resolve_zoneinfo(bad_tz)
            assert str(tz_fb) == "UTC"
            assert name_fb == "UTC"
            assert fell_back is True
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) >= 4


def test_next_daily_and_weekly_utc_boundaries_across_timezones() -> None:
    # UTC before, exact, and after target hour
    assert next_daily_utc(dt.datetime(2026, 3, 4, 6, 30, tzinfo=dt.UTC), "UTC", 9) == dt.datetime(
        2026, 3, 4, 9, 0, tzinfo=dt.UTC
    )
    assert next_daily_utc(dt.datetime(2026, 3, 4, 9, 0, tzinfo=dt.UTC), "UTC", 9) == dt.datetime(
        2026, 3, 5, 9, 0, tzinfo=dt.UTC
    )
    assert next_daily_utc(dt.datetime(2026, 3, 4, 15, 0, tzinfo=dt.UTC), "UTC", 9) == dt.datetime(
        2026, 3, 5, 9, 0, tzinfo=dt.UTC
    )

    # Asia/Kolkata (+05:30 fixed half-hour offset): 03:00Z = 08:30 IST -> same day 09:00 IST = 03:30Z
    assert next_daily_utc(dt.datetime(2026, 3, 4, 3, 0, tzinfo=dt.UTC), "Asia/Kolkata", 9) == dt.datetime(
        2026, 3, 4, 3, 30, tzinfo=dt.UTC
    )
    # 03:30Z = 09:00 IST -> advances to next day 09:00 IST
    assert next_daily_utc(dt.datetime(2026, 3, 4, 3, 30, tzinfo=dt.UTC), "Asia/Kolkata", 9) == dt.datetime(
        2026, 3, 5, 3, 30, tzinfo=dt.UTC
    )

    # Node weekday mapping (0=Sun..6=Sat)
    assert node_weekday(dt.date(2026, 3, 8)) == 0  # Sunday
    assert node_weekday(dt.date(2026, 3, 9)) == 1  # Monday
    assert node_weekday(dt.date(2026, 3, 14)) == 6  # Saturday

    # Weekly schedule across wrap-around (Wednesday 2026-03-04 -> Sunday 2026-03-08) in America/New_York
    wed = dt.datetime(2026, 3, 4, 18, 0, tzinfo=dt.UTC)
    assert next_weekly_utc(wed, "America/New_York", 0, 9) == dt.datetime(2026, 3, 8, 13, 0, tzinfo=dt.UTC)
    # Target day already at exact target hour -> +7 days
    sun_at_hour = dt.datetime(2026, 3, 8, 13, 0, tzinfo=dt.UTC)
    assert next_weekly_utc(sun_at_hour, "America/New_York", 0, 9) == dt.datetime(2026, 3, 15, 13, 0, tzinfo=dt.UTC)


def test_dst_spring_forward_and_fall_back_match_node_intl() -> None:
    svc = NotificationSchedulerService()
    profile_spring = NotificationProfile(
        user_id="user-dst-1",
        opt_in=NotificationOptIn(daily_check_in_reminder=True, weekly_reflection=True, community_replies=False),
        schedule=NotificationSchedulePref(
            timezone="America/New_York",
            daily_reminder_hour_local=2,
            weekly_reflection_day_local=0,
            weekly_reflection_hour_local=9,
        ),
    )
    spring_now = dt.datetime(2026, 3, 8, 5, 30, tzinfo=dt.UTC)  # 00:30 EST just before spring forward
    spring_jobs = svc.build_scheduled_jobs(profile_spring, now_utc=spring_now)
    assert [(j.type, j.scheduled_at_utc) for j in spring_jobs] == [
        ("DAILY_CHECK_IN_REMINDER", "2026-03-08T07:00:00.000Z"),
        ("WEEKLY_REFLECTION", "2026-03-08T13:00:00.000Z"),
    ]
    assert "optIn" not in spring_jobs[0].payload
    daily_only = svc.build_daily_check_in_reminder_job(profile_spring, now_utc=spring_now)
    assert daily_only is not None
    assert daily_only.scheduled_at_utc == "2026-03-08T07:00:00.000Z"
    assert daily_only.payload["optIn"] is True

    profile_fall = NotificationProfile(
        user_id="user-dst-2",
        opt_in=NotificationOptIn(daily_check_in_reminder=True, weekly_reflection=True, community_replies=False),
        schedule=NotificationSchedulePref(
            timezone="America/New_York",
            daily_reminder_hour_local=1,
            weekly_reflection_day_local=0,
            weekly_reflection_hour_local=9,
        ),
    )
    fall_now = dt.datetime(2026, 11, 1, 4, 30, tzinfo=dt.UTC)  # 00:30 EDT just before fall back
    fall_jobs = svc.build_scheduled_jobs(profile_fall, now_utc=fall_now)
    assert [(j.type, j.scheduled_at_utc) for j in fall_jobs] == [
        ("DAILY_CHECK_IN_REMINDER", "2026-11-01T05:00:00.000Z"),
        ("WEEKLY_REFLECTION", "2026-11-01T14:00:00.000Z"),
    ]


def test_scheduler_and_request_validation_rejects_corrupt_inputs() -> None:
    svc = NotificationSchedulerService()
    bad_tz_profile = NotificationProfile(
        user_id="u1",
        opt_in=NotificationOptIn(True, True, False),
        schedule=NotificationSchedulePref("Invalid/Zone", 9, 0, 18),
    )
    with pytest.raises(AppError) as err_tz:
        svc.build_daily_check_in_reminder_job(bad_tz_profile)
    assert err_tz.value.status == 400
    assert err_tz.value.error == "Invalid timezone"

    bad_hr_profile = NotificationProfile(
        user_id="u1",
        opt_in=NotificationOptIn(True, True, False),
        schedule=NotificationSchedulePref("UTC", 24, 0, 18),
    )
    with pytest.raises(AppError) as err_hr:
        svc.build_daily_check_in_reminder_job(bad_hr_profile)
    assert err_hr.value.status == 400

    with pytest.raises(AppError) as err_wh:
        svc.build_scheduled_jobs(
            NotificationProfile(
                user_id="u1",
                opt_in=NotificationOptIn(True, True, False),
                schedule=NotificationSchedulePref("UTC", 9, 0, -1),
            )
        )
    assert err_wh.value.status == 400

    valid_body: dict[str, Any] = {
        "optIn": {"dailyCheckInReminder": True, "weeklyReflection": False, "communityReplies": True},
        "schedule": {
            "timezone": "UTC",
            "dailyReminderHourLocal": 9,
            "weeklyReflectionDayLocal": 1,
            "weeklyReflectionHourLocal": 18,
        },
    }
    opt_in, sched, dispatch_now, uid = _validate_opt_in_and_schedule(valid_body)
    assert opt_in.daily_check_in_reminder is True
    assert sched.timezone == "UTC"
    assert dispatch_now is False
    assert uid is None

    bad_payloads: list[Any] = [
        [],
        "text",
        {"optIn": [], "schedule": valid_body["schedule"]},
        {"optIn": {**valid_body["optIn"], "dailyCheckInReminder": "yes"}, "schedule": valid_body["schedule"]},
        {"optIn": valid_body["optIn"], "schedule": {**valid_body["schedule"], "timezone": "Mars/Phobos"}},
        {"optIn": valid_body["optIn"], "schedule": {**valid_body["schedule"], "dailyReminderHourLocal": True}},
        {"optIn": valid_body["optIn"], "schedule": {**valid_body["schedule"], "weeklyReflectionDayLocal": 7}},
        {"optIn": valid_body["optIn"], "schedule": {**valid_body["schedule"], "weeklyReflectionHourLocal": -1}},
        {**valid_body, "dispatchNow": "true"},
    ]
    for payload in bad_payloads:
        with pytest.raises(AppError) as err:
            _validate_opt_in_and_schedule(payload)
        assert err.value.status == 400


def test_unified_dedupe_keys_across_sunday_and_iso_year_boundary() -> None:
    assert daily_dedupe_key("user-1", dt.date(2026, 3, 8)) == "DAILY_CHECK_IN_REMINDER:user-1:2026-03-08"

    # Sunday end of 2025-W52 vs Monday start of 2026-W01
    assert weekly_dedupe_key("user-1", dt.date(2025, 12, 28)) == "WEEKLY_REFLECTION:user-1:2025-W52"
    assert weekly_dedupe_key("user-1", dt.date(2025, 12, 29)) == "WEEKLY_REFLECTION:user-1:2026-W01"

    # Friday 2027-01-01 still belongs to ISO 2026-W53
    assert weekly_dedupe_key("user-1", dt.date(2027, 1, 1)) == "WEEKLY_REFLECTION:user-1:2026-W53"
    assert weekly_dedupe_key("user-1", dt.date(2027, 1, 4)) == "WEEKLY_REFLECTION:user-1:2027-W01"


@pytest.mark.asyncio
async def test_community_reply_job_and_adapter_dispatch_isolation(
    caplog: pytest.LogCaptureFixture,
) -> None:
    assert build_supportive_message("DAILY_CHECK_IN_REMINDER") == (
        "Small progress counts. When you are ready, take a minute for today's check-in."
    )
    assert build_supportive_message("WEEKLY_REFLECTION") == (
        "Your weekly reflection is ready. Use it as a light guide for your next steps."
    )
    assert build_supportive_message("COMMUNITY_REPLIES") == (
        "You have new community replies. Check in when it fits your schedule."
    )

    svc = NotificationSchedulerService()
    fixed_now = dt.datetime(2026, 3, 4, 12, 0, tzinfo=dt.UTC)
    with caplog.at_level(logging.WARNING, logger="app.services.notifications"):
        job = svc.build_community_reply_job(
            user_id="target-1",
            reply_count=3,
            latest_reply_at_utc="2026-03-04T11:59:00.000Z",
            timezone="Not/A_Zone",
            now_utc=fixed_now,
        )
    assert job.scheduled_at_utc == "2026-03-04T12:02:00.000Z"
    assert job.timezone == "UTC"
    assert job.payload["replyCount"] == 3
    assert any(r.levelno == logging.WARNING for r in caplog.records)

    with caplog.at_level(logging.INFO, logger="app.services.notification_adapters"):
        console_res = await ConsoleNotificationDispatcher().dispatch(job)
    assert console_res.delivered is True
    assert "channel=CONSOLE" in caplog.text

    inapp_res = await InAppNotificationDispatcher().dispatch(job)
    assert inapp_res.delivered is True
    assert inapp_res.message == build_supportive_message("COMMUNITY_REPLIES")

    class _ExplodingDispatcher:
        async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData:
            del job
            raise RuntimeError("Bearer top-secret-jwt-value-do-not-leak")

    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="app.services.notification_adapters"):
        failed_res = await safe_dispatch(_ExplodingDispatcher(), job)
    assert failed_res.delivered is False
    assert failed_res.message == "Delivery error: RuntimeError"
    assert "top-secret-jwt-value-do-not-leak" not in failed_res.message
    assert "top-secret-jwt-value-do-not-leak" not in caplog.text


@pytest.mark.asyncio
async def test_worker_loop_continuous_shutdown_and_cli_helpers(monkeypatch: pytest.MonkeyPatch) -> None:
    assert worker_mod._parse_positive_float(None, 60.0) == 60.0
    assert worker_mod._parse_positive_float("-5", 60.0) == 60.0
    assert worker_mod._parse_positive_float("12.5", 60.0) == 12.5
    assert worker_mod._parse_batch_size("0", 100) == 1
    assert worker_mod._parse_batch_size("5000", 100) == 1000
    assert worker_mod._parse_batch_size("bad", 100) == 100

    summary = format_tick_summary(WorkerTickStats(scanned_users=3, sent_daily=2, skipped_dedupe=1))
    assert summary["scannedUsers"] == 3 and summary["sentDaily"] == 2 and summary["skippedDedupe"] == 1

    stop_event = asyncio.Event()
    tick_calls = 0
    dispose_calls = 0

    async def _fake_tick(
        session_factory: Any,
        *,
        dispatcher: Any = None,
        batch_size: int = 100,
        now_utc: dt.datetime | None = None,
    ) -> WorkerTickStats:
        nonlocal tick_calls
        del session_factory, dispatcher, batch_size, now_utc
        tick_calls += 1
        if tick_calls >= 2:
            stop_event.set()
        return WorkerTickStats(scanned_users=1, sent_daily=1)

    async def _fake_dispose() -> None:
        nonlocal dispose_calls
        dispose_calls += 1

    monkeypatch.setattr(worker_mod, "get_session_factory", lambda: object())
    monkeypatch.setattr(worker_mod, "run_reminder_tick", _fake_tick)
    monkeypatch.setattr(worker_mod, "dispose_engine", _fake_dispose)

    final_stats = await worker_mod.run_worker_loop(
        once=False,
        poll_interval_seconds=0.05,
        batch_size=50,
        stop_event=stop_event,
    )
    assert tick_calls == 2
    assert dispose_calls == 1
    assert final_stats.sent_daily == 1


def test_worker_signal_handlers_and_main_once(monkeypatch: pytest.MonkeyPatch) -> None:
    stop_event = asyncio.Event()
    prev_int = signal.getsignal(signal.SIGINT)
    sigterm = getattr(signal, "SIGTERM", None)
    prev_term = signal.getsignal(sigterm) if sigterm is not None else None
    try:
        worker_mod._install_signal_handlers(stop_event)
        handler = signal.getsignal(signal.SIGINT)
        assert callable(handler)
        handler(signal.SIGINT, None)
        assert stop_event.is_set() is True
    finally:
        signal.signal(signal.SIGINT, prev_int)
        if sigterm is not None and prev_term is not None:
            signal.signal(sigterm, prev_term)

    recorded: dict[str, Any] = {}

    async def _fake_loop(
        *,
        once: bool = False,
        poll_interval_seconds: float = 60.0,
        batch_size: int = 100,
        dispatcher: Any = None,
        stop_event: asyncio.Event | None = None,
    ) -> WorkerTickStats:
        recorded["once"] = once
        recorded["poll"] = poll_interval_seconds
        recorded["batch"] = batch_size
        recorded["dispatcher"] = dispatcher
        recorded["stop_event"] = stop_event
        return WorkerTickStats()

    monkeypatch.setattr(worker_mod, "run_worker_loop", _fake_loop)
    rc = worker_mod.main(["--once", "--batch-size", "25", "--poll-interval", "15"])
    assert rc == 0
    assert recorded["once"] is True
    assert recorded["batch"] == 25
    assert recorded["poll"] == 15.0
