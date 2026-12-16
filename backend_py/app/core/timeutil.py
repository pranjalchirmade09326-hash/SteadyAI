from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo


def _resolve_tz(tz: str) -> tzinfo:
    return UTC if tz.upper() == "UTC" else ZoneInfo(tz)


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(UTC)


def utc_day_start(now: datetime | None = None) -> datetime:
    """Return UTC midnight for the given timestamp (or current UTC time)."""
    target = utc_now() if now is None else now
    utc_dt = target.replace(tzinfo=UTC) if target.tzinfo is None else target.astimezone(UTC)
    return utc_dt.replace(hour=0, minute=0, second=0, microsecond=0)


def day_key(value: datetime | date, tz: str = "UTC") -> str:
    """Format a datetime or date as YYYY-MM-DD in the given IANA timezone."""
    if isinstance(value, datetime):
        utc_dt = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return utc_dt.astimezone(_resolve_tz(tz)).date().isoformat()
    return value.isoformat()


def current_streak(day_keys: set[str], now: datetime | None = None, tz: str = "UTC") -> int:
    """Compute consecutive active day streak ending today or yesterday in the given timezone."""
    if not day_keys:
        return 0

    target = utc_now() if now is None else now
    utc_dt = target.replace(tzinfo=UTC) if target.tzinfo is None else target.astimezone(UTC)
    anchor_date = utc_dt.astimezone(_resolve_tz(tz)).date()

    if anchor_date.isoformat() in day_keys:
        cursor = anchor_date
    elif (anchor_date - timedelta(days=1)).isoformat() in day_keys:
        cursor = anchor_date - timedelta(days=1)
    else:
        return 0

    streak = 0
    while cursor.isoformat() in day_keys:
        streak += 1
        cursor -= timedelta(days=1)
    return streak
