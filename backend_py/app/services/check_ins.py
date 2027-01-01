from __future__ import annotations

import datetime as dt
import re
import uuid
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.models.check_in import DailyWellnessCheckIn
from app.models.enums import DailyParticipationStatus
from app.schemas.check_ins import (
    HABIT_KEYS,
    VALID_CONSISTENCY_STATUSES,
    VALID_MOODS,
    CheckInConsistencyMetric,
    DailyCheckInCreatedItemSchema,
    DailyCheckInCreateResponse,
    DailyCheckInListItemSchema,
    DailyCheckInListResponse,
)

_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATE_RANGE_ERROR = "from and to must be valid dates within a 366-day range"
_INVALID_BODY_ERROR = (
    "Provide a valid mood, habits, water intake, consistency, and reflection (max 500 characters)."
)
_DUPLICATE_CHECKIN_ERROR = "You already completed today\u2019s check-in."


def parse_iso_day(value: str | None) -> dt.date | None:
    """Parse strict YYYY-MM-DD calendar date matching Node parseDay."""
    if not isinstance(value, str) or not _DAY_RE.match(value):
        return None
    try:
        parsed = dt.date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.isoformat() == value else None


def resolve_check_in_date_range(
    *,
    today: dt.date,
    from_raw: str | None,
    to_raw: str | None,
) -> tuple[dt.date, dt.date]:
    """Resolve and validate GET /check-ins date bounds (max 366 inclusive days)."""
    default_from = today - dt.timedelta(days=29)
    from_date = default_from if from_raw is None else parse_iso_day(from_raw)
    to_date = today if to_raw is None else parse_iso_day(to_raw)
    if from_date is None or to_date is None or from_date > to_date or (to_date - from_date).days > 365:
        raise AppError(400, _DATE_RANGE_ERROR)
    return from_date, to_date


def _js_round_percentage(active_days: int, total_days: int) -> int:
    raw = (Decimal(active_days) * Decimal(100)) / Decimal(total_days)
    return int(raw.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def compute_consistency_metric(
    entry_dates: list[dt.date],
    *,
    today: dt.date,
    start: dt.date,
) -> CheckInConsistencyMetric:
    """Compute weekly/monthly aggregate matching Node Math.round((activeDays / days) * 100)."""
    days_elapsed = (today - start).days + 1
    active_days = sum(1 for d in entry_dates if d >= start)
    return CheckInConsistencyMetric(
        check_ins=active_days,
        days=days_elapsed,
        percentage=_js_round_percentage(active_days, days_elapsed),
    )


def validate_check_in_payload(raw: Any) -> dict[str, Any]:
    """Validate POST /check-ins payload mirroring Node isValidBody exactly."""
    if not isinstance(raw, dict):
        raise AppError(400, _INVALID_BODY_ERROR)
    mood = raw.get("mood")
    consistency = raw.get("consistency")
    water = raw.get("waterIntakeMl")
    if not isinstance(mood, str) or mood not in VALID_MOODS:
        raise AppError(400, _INVALID_BODY_ERROR)
    if not isinstance(consistency, str) or consistency not in VALID_CONSISTENCY_STATUSES:
        raise AppError(400, _INVALID_BODY_ERROR)
    if type(water) is not int or water < 0 or water > 20_000:
        raise AppError(400, _INVALID_BODY_ERROR)
    for key in HABIT_KEYS:
        if key not in raw or type(raw[key]) is not bool:
            raise AppError(400, _INVALID_BODY_ERROR)
    if "reflection" in raw:
        reflection_raw = raw["reflection"]
        if not isinstance(reflection_raw, str) or len(reflection_raw) > 500:
            raise AppError(400, _INVALID_BODY_ERROR)
        reflection = reflection_raw.strip() or None
    else:
        reflection = None
    return {
        "mood": mood,
        "consistency": DailyParticipationStatus(consistency),
        "water_intake_ml": water,
        "physical_activity": raw["physicalActivity"],
        "healthy_eating": raw["healthyEating"],
        "sleep_quality": raw["sleepQuality"],
        "mindfulness": raw["mindfulness"],
        "reflection": reflection,
    }


def _date_to_utc_midnight(value: dt.date) -> dt.datetime:
    return dt.datetime(value.year, value.month, value.day, tzinfo=dt.UTC)


async def list_daily_check_ins(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    from_raw: str | None = None,
    to_raw: str | None = None,
) -> DailyCheckInListResponse:
    today = timeutil.utc_now().date()
    from_date, to_date = resolve_check_in_date_range(today=today, from_raw=from_raw, to_raw=to_raw)

    stmt = (
        select(DailyWellnessCheckIn)
        .where(
            DailyWellnessCheckIn.user_id == user_id,
            DailyWellnessCheckIn.entry_date >= from_date,
            DailyWellnessCheckIn.entry_date <= to_date,
        )
        .order_by(DailyWellnessCheckIn.entry_date.desc())
    )
    entries = list((await session.execute(stmt)).scalars().all())
    entry_dates = [e.entry_date for e in entries]
    last_7_start = today - dt.timedelta(days=6)
    last_30_start = today - dt.timedelta(days=29)

    items = [
        DailyCheckInListItemSchema(
            id=e.id,
            user_id=e.user_id,
            check_in_date=_date_to_utc_midnight(e.check_in_date),
            entry_date=e.entry_date.isoformat(),
            mood=e.mood.upper(),
            habits=e.habits,
            water_intake_ml=e.water_intake_ml,
            physical_activity=e.physical_activity,
            healthy_eating=e.healthy_eating,
            sleep_quality=e.sleep_quality,
            mindfulness=e.mindfulness,
            consistency=e.consistency,
            reflection=e.reflection,
            reflection_prompt=e.reflection_prompt,
            reflection_text=e.reflection_text,
            encouragement=e.encouragement,
            created_at=e.created_at,
            updated_at=e.updated_at,
        )
        for e in entries
    ]
    return DailyCheckInListResponse(
        items=items,
        today=today.isoformat(),
        weekly=compute_consistency_metric(entry_dates, today=today, start=last_7_start),
        monthly=compute_consistency_metric(entry_dates, today=today, start=last_30_start),
    )


async def create_daily_check_in(
    session: AsyncSession,
    user_id: uuid.UUID,
    raw_body: Any,
) -> DailyCheckInCreateResponse:
    validated = validate_check_in_payload(raw_body)
    entry_date = timeutil.utc_now().date()
    habits = {
        "waterIntakeMl": validated["water_intake_ml"],
        "physicalActivity": validated["physical_activity"],
        "healthyEating": validated["healthy_eating"],
        "sleepQuality": validated["sleep_quality"],
        "mindfulness": validated["mindfulness"],
    }
    row = DailyWellnessCheckIn(
        user_id=user_id,
        check_in_date=entry_date,
        entry_date=entry_date,
        mood=validated["mood"],
        habits=habits,
        water_intake_ml=validated["water_intake_ml"],
        physical_activity=validated["physical_activity"],
        healthy_eating=validated["healthy_eating"],
        sleep_quality=validated["sleep_quality"],
        mindfulness=validated["mindfulness"],
        consistency=validated["consistency"],
        reflection=validated["reflection"],
        reflection_text=validated["reflection"],
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        pgcode = getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None)
        if pgcode == "23505" or "unique" in str(exc).lower():
            raise AppError(409, _DUPLICATE_CHECKIN_ERROR) from exc
        raise
    await session.refresh(row)

    return DailyCheckInCreateResponse(
        item=DailyCheckInCreatedItemSchema(
            id=row.id,
            user_id=row.user_id,
            check_in_date=_date_to_utc_midnight(row.check_in_date),
            entry_date=_date_to_utc_midnight(row.entry_date),
            mood=row.mood,
            habits=row.habits,
            water_intake_ml=row.water_intake_ml,
            physical_activity=row.physical_activity,
            healthy_eating=row.healthy_eating,
            sleep_quality=row.sleep_quality,
            mindfulness=row.mindfulness,
            consistency=row.consistency,
            reflection=row.reflection,
            reflection_prompt=row.reflection_prompt,
            reflection_text=row.reflection_text,
            encouragement=row.encouragement,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
    )
