from __future__ import annotations

import datetime as dt

import pytest

from app.core.errors import AppError
from app.services.challenges import is_valid_challenge_uuid
from app.services.check_ins import (
    compute_consistency_metric,
    parse_iso_day,
    resolve_check_in_date_range,
    validate_check_in_payload,
)
from app.services.user import validate_password_change_payload, validate_settings_payload


def test_challenge_uuid_v1_8_regex() -> None:
    assert is_valid_challenge_uuid("50000000-0000-4000-8000-000000000001") is True
    assert is_valid_challenge_uuid("50000000-0000-1000-8000-000000000001") is True
    assert is_valid_challenge_uuid("50000000-0000-8000-b000-000000000001") is True
    assert is_valid_challenge_uuid("50000000-0000-0000-8000-000000000001") is False  # version 0
    assert is_valid_challenge_uuid("50000000-0000-9000-8000-000000000001") is False  # version 9
    assert is_valid_challenge_uuid("50000000-0000-4000-7000-000000000001") is False  # variant 7
    assert is_valid_challenge_uuid("not-a-uuid") is False


def test_check_in_date_parsing_and_range_validation() -> None:
    assert parse_iso_day("2024-02-29") == dt.date(2024, 2, 29)
    assert parse_iso_day("2026-02-30") is None
    assert parse_iso_day("2026-2-01") is None
    assert parse_iso_day(None) is None

    today = dt.date(2026, 12, 19)
    assert resolve_check_in_date_range(today=today, from_raw=None, to_raw=None) == (
        dt.date(2026, 11, 20),
        today,
    )
    # 366 inclusive days (diff == 365) is allowed; 367 inclusive days (diff == 366) fails
    start_366 = (today - dt.timedelta(days=365)).isoformat()
    start_367 = (today - dt.timedelta(days=366)).isoformat()
    assert resolve_check_in_date_range(today=today, from_raw=start_366, to_raw=today.isoformat()) == (
        today - dt.timedelta(days=365),
        today,
    )
    with pytest.raises(AppError) as exc:
        resolve_check_in_date_range(today=today, from_raw=start_367, to_raw=today.isoformat())
    assert exc.value.status == 400
    assert exc.value.error == "from and to must be valid dates within a 366-day range"

    with pytest.raises(AppError):
        resolve_check_in_date_range(today=today, from_raw="2026-12-20", to_raw="2026-12-19")


def test_check_in_consistency_aggregates_and_js_rounding() -> None:
    today = dt.date(2026, 12, 19)
    dates = [
        dt.date(2026, 12, 18),  # -1d (weekly & monthly)
        dt.date(2026, 12, 13),  # -6d (weekly boundary IN)
        dt.date(2026, 12, 12),  # -7d (weekly boundary OUT, monthly IN)
        dt.date(2026, 11, 20),  # -29d (monthly boundary IN)
        dt.date(2026, 11, 19),  # -30d (monthly boundary OUT)
    ]
    weekly = compute_consistency_metric(dates, today=today, start=today - dt.timedelta(days=6))
    monthly = compute_consistency_metric(dates, today=today, start=today - dt.timedelta(days=29))
    assert (weekly.check_ins, weekly.days, weekly.percentage) == (2, 7, 29)
    assert (monthly.check_ins, monthly.days, monthly.percentage) == (4, 30, 13)

    # Half-up check matching JS Math.round(0.5) == 1
    half_up = compute_consistency_metric(
        [dt.date(2026, 12, 19)],
        today=today,
        start=today - dt.timedelta(days=199),
    )
    assert half_up.percentage == 1


def test_validate_check_in_payload() -> None:
    base = {
        "mood": "HAPPY",
        "waterIntakeMl": 2000,
        "physicalActivity": True,
        "healthyEating": False,
        "sleepQuality": True,
        "mindfulness": False,
        "consistency": "COMPLETED",
    }
    parsed = validate_check_in_payload({**base, "reflection": "  nice  "})
    assert parsed["reflection"] == "nice"
    assert validate_check_in_payload({**base, "reflection": "   "})["reflection"] is None

    for bad in (
        {**base, "mood": "happy"},
        {**base, "waterIntakeMl": True},
        {**base, "waterIntakeMl": 1.5},
        {**base, "waterIntakeMl": -1},
        {**base, "waterIntakeMl": 20001},
        {**base, "physicalActivity": 1},
        {**base, "reflection": None},
        {**base, "reflection": "x" * 501},
        [],
    ):
        with pytest.raises(AppError) as exc:
            validate_check_in_payload(bad)
        assert exc.value.status == 400


def test_validate_settings_payload_patch_null_vs_omitted() -> None:
    prof, notifs = validate_settings_payload({})
    assert prof == {}
    assert notifs is None

    prof2, notifs2 = validate_settings_payload(
        {
            "age": None,
            "avatarUrl": None,
            "primaryGoal": None,
            "email": "  USER@Example.COM  ",
            "wellnessInterests": ["  sleep  ", "", "sleep"],
            "unknownExtra": 42,
            "notifications": {"pushNotifications": False},
        }
    )
    assert prof2 == {
        "primary_goal": None,
        "email": "user@example.com",
        "age": None,
        "avatar_url": None,
        "wellness_interests": ["sleep", "sleep"],
    }
    assert "display_name" not in prof2
    assert notifs2 == {"pushNotifications": False}

    for bad in (
        {"displayName": None},
        {"displayName": "   "},
        {"displayName": "x" * 81},
        {"age": 12},
        {"age": 121},
        {"age": 20.5},
        {"age": True},
        {"avatarUrl": "http://example.com/a.png"},
        {"avatarUrl": "javascript:alert(1)"},
        {"primaryGoal": "g" * 121},
        {"dietaryPreferences": [f"d{i}" for i in range(21)]},
        {"wellnessInterests": ["w" * 51]},
        {"shareHealthData": "true"},
        {"notifications": {"badKey": True}},
        {"notifications": {"pushNotifications": 1}},
        {"notifications": ["x"]},
        {"notifications": []},
    ):
        with pytest.raises(AppError) as exc:
            validate_settings_payload(bad)
        assert exc.value.status == 400


def test_validate_password_change_payload() -> None:
    assert validate_password_change_payload({"currentPassword": "old", "newPassword": "a" * 8}) == (
        "old",
        "a" * 8,
    )
    assert validate_password_change_payload({"currentPassword": "", "newPassword": "b" * 128}) == (
        "",
        "b" * 128,
    )
    for bad in (
        None,
        {},
        {"currentPassword": 123, "newPassword": "validpassword"},
        {"currentPassword": "old", "newPassword": "7chars!"},
        {"currentPassword": "old", "newPassword": "x" * 129},
    ):
        with pytest.raises(AppError) as exc:
            validate_password_change_payload(bad)
        assert exc.value.status == 400
