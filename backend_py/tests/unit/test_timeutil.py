from __future__ import annotations

import datetime as dt

from app.core.timeutil import current_streak, day_key, utc_day_start


def test_utc_day_start_normalizes_aware_and_naive() -> None:
    aware = dt.datetime(2026, 12, 7, 23, 45, 12, 999000, tzinfo=dt.UTC)
    naive = dt.datetime(2026, 12, 7, 5, 10, 0)
    assert utc_day_start(aware) == dt.datetime(2026, 12, 7, 0, 0, 0, tzinfo=dt.UTC)
    assert utc_day_start(naive) == dt.datetime(2026, 12, 7, 0, 0, 0, tzinfo=dt.UTC)


def test_day_key_respects_timezone() -> None:
    utc_dt = dt.datetime(2026, 12, 7, 20, 30, 0, tzinfo=dt.UTC)
    assert day_key(utc_dt, "UTC") == "2026-12-07"
    assert day_key(utc_dt, "Asia/Kolkata") == "2026-12-08"


def test_current_streak_edge_cases() -> None:
    now = dt.datetime(2026, 12, 7, 14, 0, 0, tzinfo=dt.UTC)

    assert current_streak(set(), now) == 0
    assert current_streak({"2026-12-07"}, now) == 1
    assert current_streak({"2026-12-06"}, now) == 1
    assert current_streak({"2026-12-05"}, now) == 0
    assert current_streak({"2026-12-07", "2026-12-05", "2026-12-04"}, now) == 1
    assert current_streak({"2026-12-06", "2026-12-05", "2026-12-04", "2026-12-02"}, now) == 3

    long_run = {(dt.date(2026, 12, 7) - dt.timedelta(days=i)).isoformat() for i in range(45)}
    assert current_streak(long_run, now) == 45
