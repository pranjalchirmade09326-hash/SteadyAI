from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.models.base import utcnow
from app.models.enums import HealthConnectionStatus, HealthProvider, HealthRecordType, SyncBatchStatus
from app.models.health import HealthRecord, HealthSyncBatch, UserHealthConnection
from app.schemas.health import (
    ActiveZoneMinutesSummarySchema,
    ActivityMinutesSummarySchema,
    AvgValueUnitSchema,
    BloodPressureSummarySchema,
    ConnectSummaryMetricsSchema,
    ConnectSummaryRequest,
    ConnectSummaryResponse,
    DailyMetricPointSchema,
    HealthRecordTypeSchema,
    HealthRecordTypesResponse,
    HeartRateSummarySchema,
    HrvSummarySchema,
    LatestValueUnitSchema,
    StepsSummarySchema,
    VitalsSummaryResponse,
)

DEFAULT_HEALTH_CONNECT_DEVICE_ID = "health-connect-stub-device"

STATIC_HEALTH_RECORD_TYPES: tuple[tuple[str, str, str], ...] = (
    ("STEPS", "Daily step count", "steps"),
    ("HEART_RATE", "Heart rate readings", "bpm"),
    ("RESTING_HEART_RATE", "Resting heart rate (PHIA)", "bpm"),
    ("HRV_RESTING", "Heart rate variability at rest (PHIA)", "ms"),
    ("ACTIVE_ZONE_MINUTES", "Minutes in active heart rate zones (PHIA)", "minutes"),
    ("VO2_MAX", "Estimated VO2 max (PHIA)", "mL/kg/min"),
    ("BLOOD_PRESSURE", "Blood pressure readings (PHIA)", "mmHg"),
    ("OXYGEN_SATURATION", "Blood oxygen saturation (PHIA)", "%"),
    ("RESPIRATORY_RATE", "Breaths per minute (PHIA)", "breaths/min"),
    ("BODY_TEMPERATURE", "Body temperature (PHIA)", "\u00b0C"),
    ("SLEEP_SESSION", "Sleep tracking sessions", "minutes"),
    ("WORKOUT", "Workout sessions", "minutes"),
    ("WEIGHT", "Body weight", "kg"),
    ("HEIGHT", "Height", "cm"),
    ("BLOOD_GLUCOSE", "Blood glucose levels", "mg/dL"),
)


def list_health_record_types() -> HealthRecordTypesResponse:
    """Return static list of supported Health Connect record types."""
    return HealthRecordTypesResponse(
        record_types=[
            HealthRecordTypeSchema(type=rec_type, description=desc, unit=unit)
            for rec_type, desc, unit in STATIC_HEALTH_RECORD_TYPES
        ]
    )


def _normalize_non_negative_int(value: float, field: str) -> int:
    if not math.isfinite(value) or value < 0:
        raise AppError(400, f"{field} must be a non-negative number")
    return math.floor(value)


def _start_of_utc_day(raw_date: str) -> datetime:
    cleaned = raw_date.strip()
    if not cleaned:
        raise AppError(400, "date must be a valid ISO-8601 date string")
    try:
        parsed = datetime.fromisoformat(cleaned)
    except ValueError as exc:
        raise AppError(400, "date must be a valid ISO-8601 date string") from exc
    utc_dt = parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
    return utc_dt.replace(hour=0, minute=0, second=0, microsecond=0)


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)


def _num(val: float) -> int | float:
    return int(val) if float(val).is_integer() else round(val, 2)


async def ingest_connect_summary(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: ConnectSummaryRequest,
) -> ConnectSummaryResponse:
    """Ingest daily aggregated steps and activityMinutes from Health Connect inside one transaction."""
    steps = _normalize_non_negative_int(payload.steps, "steps")
    activity_minutes = _normalize_non_negative_int(payload.activity_minutes, "activityMinutes")
    day_start = _start_of_utc_day(payload.date)
    day_end = day_start + timedelta(days=1)
    day_str = day_start.date().isoformat()
    device_install_id = (payload.device_install_id or "").strip() or DEFAULT_HEALTH_CONNECT_DEVICE_ID

    now = utcnow()
    conn_stmt = (
        pg_insert(UserHealthConnection)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            provider=HealthProvider.HEALTH_CONNECT,
            status=HealthConnectionStatus.ACTIVE,
            granted_scopes=["read_steps", "read_activity"],
            device_install_id=device_install_id,
            last_synced_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[
                UserHealthConnection.user_id,
                UserHealthConnection.provider,
                UserHealthConnection.device_install_id,
            ],
            set_={
                "status": HealthConnectionStatus.ACTIVE,
                "lastSyncedAt": now,
                "updatedAt": now,
            },
        )
        .returning(UserHealthConnection.id)
    )
    conn_id = (await session.execute(conn_stmt)).scalar_one()

    sync_batch = HealthSyncBatch(
        connection_id=conn_id,
        started_at=now,
        completed_at=now,
        status=SyncBatchStatus.COMPLETED,
        records_received=2,
        created_at=now,
        updated_at=now,
    )
    session.add(sync_batch)
    await session.flush()

    records_spec = (
        (
            f"agg:{day_str}:steps",
            HealthRecordType.STEPS,
            Decimal(steps),
            "count",
            {
                "summaryOnly": True,
                "rawHealthDataIncluded": False,
                "metric": "steps",
                "source": "health-connect-stub",
            },
        ),
        (
            f"agg:{day_str}:activity_minutes",
            HealthRecordType.WORKOUT,
            Decimal(activity_minutes),
            "minute",
            {
                "summaryOnly": True,
                "rawHealthDataIncluded": False,
                "metric": "activity_minutes",
                "source": "health-connect-stub",
            },
        ),
    )

    for ext_id, rec_type, val, unit, meta in records_spec:
        rec_stmt = (
            pg_insert(HealthRecord)
            .values(
                id=uuid.uuid4(),
                user_id=user_id,
                connection_id=conn_id,
                sync_batch_id=sync_batch.id,
                external_record_id=ext_id,
                type=rec_type,
                start_time=day_start,
                end_time=day_end,
                value=val,
                unit=unit,
                source_app=payload.source_app,
                metadata_json=meta,
                source_updated_at=now,
                created_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[
                    HealthRecord.connection_id,
                    HealthRecord.external_record_id,
                    HealthRecord.type,
                ],
                set_={
                    "syncBatchId": sync_batch.id,
                    "startTime": day_start,
                    "endTime": day_end,
                    "value": val,
                    "unit": unit,
                    "sourceApp": payload.source_app,
                    "metadata": meta,
                    "sourceUpdatedAt": now,
                    "updatedAt": now,
                },
            )
        )
        await session.execute(rec_stmt)

    await session.commit()

    return ConnectSummaryResponse(
        connection_id=conn_id,
        sync_batch_id=sync_batch.id,
        date=day_str,
        records_upserted=2,
        summary=ConnectSummaryMetricsSchema(steps=steps, activity_minutes=activity_minutes),
    )


async def get_vitals_summary(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    period_days: int = 7,
) -> VitalsSummaryResponse:
    """Aggregate vitals and activity HealthRecord rows over the rolling N-day UTC window."""
    clamped_days = min(max(period_days, 1), 90)
    now = timeutil.utc_now()
    cutoff = now - timedelta(days=clamped_days)

    records = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(HealthRecord.user_id == user_id, HealthRecord.start_time >= cutoff)
                .order_by(HealthRecord.start_time.asc())
            )
        ).all()
    )

    steps_rows = [r for r in records if r.type == HealthRecordType.STEPS]
    workout_rows = [r for r in records if r.type == HealthRecordType.WORKOUT]
    active_zone_rows = [r for r in records if r.type == HealthRecordType.ACTIVE_ZONE_MINUTES]
    rhr_rows = [r for r in records if r.type == HealthRecordType.RESTING_HEART_RATE]
    hrv_rows = [r for r in records if r.type == HealthRecordType.HRV_RESTING]
    vo2_rows = [r for r in records if r.type == HealthRecordType.VO2_MAX]
    bp_rows = [r for r in records if r.type == HealthRecordType.BLOOD_PRESSURE]
    spo2_rows = [r for r in records if r.type == HealthRecordType.OXYGEN_SATURATION]
    weight_rows = [r for r in records if r.type == HealthRecordType.WEIGHT]

    steps_total = round(sum(float(r.value or 0) for r in steps_rows))
    steps_daily = [
        DailyMetricPointSchema(date=r.start_time, value=_num(float(r.value or 0)))
        for r in steps_rows
    ]

    activity_total = round(sum(float(r.value or 0) for r in workout_rows))

    azm_total = (
        round(sum(float(r.value or 0) for r in active_zone_rows))
        if active_zone_rows
        else None
    )
    azm_daily = [
        DailyMetricPointSchema(date=r.start_time, value=_num(float(r.value or 0)))
        for r in active_zone_rows
    ]

    rhr_vals = [float(r.value) for r in rhr_rows if r.value is not None]
    rhr_avg = _js_round(sum(rhr_vals) / len(rhr_vals)) if rhr_vals else None

    hrv_vals = [float(r.value) for r in hrv_rows if r.value is not None]
    hrv_avg = _js_round(sum(hrv_vals) / len(hrv_vals)) if hrv_vals else None

    spo2_vals = [float(r.value) for r in spo2_rows if r.value is not None]
    spo2_avg = _js_round(sum(spo2_vals) / len(spo2_vals)) if spo2_vals else None

    vo2_latest = (
        _num(float(vo2_rows[-1].value))
        if vo2_rows and vo2_rows[-1].value is not None
        else None
    )
    weight_latest = (
        _num(float(weight_rows[-1].value))
        if weight_rows and weight_rows[-1].value is not None
        else None
    )

    return VitalsSummaryResponse(
        period_days=clamped_days,
        generated_at=now,
        steps=StepsSummarySchema(total=steps_total, daily=steps_daily),
        activity_minutes=ActivityMinutesSummarySchema(total=activity_total, entries=len(workout_rows)),
        active_zone_minutes=ActiveZoneMinutesSummarySchema(total=azm_total, daily=azm_daily),
        heart_rate=HeartRateSummarySchema(resting_avg=rhr_avg, unit="bpm", readings=len(rhr_rows)),
        hrv=HrvSummarySchema(avg=hrv_avg, unit="ms", readings=len(hrv_rows)),
        vo2_max=LatestValueUnitSchema(latest=vo2_latest, unit="mL/kg/min"),
        blood_pressure=BloodPressureSummarySchema(readings=len(bp_rows)),
        oxygen_saturation=AvgValueUnitSchema(avg=spo2_avg, unit="%"),
        weight=LatestValueUnitSchema(latest=weight_latest, unit="kg"),
        total_records=len(records),
    )
