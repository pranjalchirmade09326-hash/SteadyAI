from __future__ import annotations

import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.core.timeutil import current_streak, day_key, utc_day_start
from app.models.base import utcnow
from app.models.enums import HealthConnectionStatus, HealthProvider, HealthRecordType, SyncBatchStatus
from app.models.exercise import ExerciseMedia
from app.models.health import HealthRecord, HealthSyncBatch, UserHealthConnection
from app.schemas.workouts import (
    ExerciseMediaResponse,
    TodayWorkoutItemSchema,
    TodayWorkoutsResponse,
    UpdateWorkoutPreferencesRequest,
    WorkoutDedupLogResponse,
    WorkoutHistoryResponse,
    WorkoutLogResponse,
    WorkoutPreferencesResponse,
    WorkoutSessionSummaryRequest,
)

DEFAULT_WIDGET_DEVICE_ID = "steadyai-workout-widget"
WORKOUT_PREFERENCES_EXTERNAL_ID = "workout-preferences"
WORKOUT_SESSION_PREFIX = "workout-session:"

ALLOWED_IMPACT = frozenset({"LOW", "MEDIUM", "HIGH"})
ALLOWED_EQUIPMENT = frozenset({"NONE", "HOME", "GYM"})
ALLOWED_FEEDBACK = frozenset({"TOO_EASY", "JUST_RIGHT", "TOO_HARD"})


def _clamp_duration(minutes: float | None) -> int:
    if minutes is None or not math.isfinite(minutes):
        return 25
    return min(max(round(minutes), 5), 90)


def _number_or_float(val: float) -> int | float:
    return int(val) if float(val).is_integer() else val


def _parse_optional_iso(raw_ts: str | None, field: str) -> datetime | None:
    if raw_ts is None or not raw_ts.strip():
        return None
    try:
        parsed = datetime.fromisoformat(raw_ts.strip())
    except ValueError as exc:
        raise AppError(400, f"Invalid {field} timestamp") from exc
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


async def _upsert_workout_connection(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    device_install_id: str,
    now: datetime,
) -> uuid.UUID:
    stmt = (
        pg_insert(UserHealthConnection)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            provider=HealthProvider.HEALTH_CONNECT,
            status=HealthConnectionStatus.ACTIVE,
            granted_scopes=["write_workout_summary"],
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
    row = (await session.execute(stmt)).one()
    return row[0]


async def get_workout_preferences(session: AsyncSession, user_id: uuid.UUID) -> WorkoutPreferencesResponse:
    """Read stored workout preferences from HealthRecord or return defaults."""
    record = await session.scalar(
        select(HealthRecord)
        .where(
            HealthRecord.user_id == user_id,
            HealthRecord.type == HealthRecordType.WORKOUT,
            HealthRecord.external_record_id == WORKOUT_PREFERENCES_EXTERNAL_ID,
        )
        .order_by(HealthRecord.updated_at.desc())
        .limit(1)
    )
    if record is None or not isinstance(record.metadata_json, dict):
        return WorkoutPreferencesResponse(
            preferred_duration_minutes=25,
            preferred_impact="LOW",
            equipment="NONE",
            auto_post_check_in=True,
            updated_at=None,
        )

    meta = record.metadata_json
    raw_dur = meta.get("preferredDurationMinutes")
    dur = _clamp_duration(float(raw_dur)) if isinstance(raw_dur, (int, float)) and not isinstance(raw_dur, bool) else 25
    impact = str(meta.get("preferredImpact") or "LOW").upper()
    if impact not in ALLOWED_IMPACT:
        impact = "LOW"
    equipment = str(meta.get("equipment") or "NONE").upper()
    if equipment not in ALLOWED_EQUIPMENT:
        equipment = "NONE"
    auto_post = meta.get("autoPostCheckIn")
    auto_post_bool = auto_post if isinstance(auto_post, bool) else True

    updated_raw = meta.get("updatedAt")
    updated_at: datetime | None = record.updated_at
    if isinstance(updated_raw, str):
        try:
            updated_at = datetime.fromisoformat(updated_raw)
        except ValueError:
            updated_at = record.updated_at

    return WorkoutPreferencesResponse(
        preferred_duration_minutes=dur,
        preferred_impact=impact,
        equipment=equipment,
        auto_post_check_in=auto_post_bool,
        updated_at=updated_at,
    )


async def update_workout_preferences(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: UpdateWorkoutPreferencesRequest,
) -> WorkoutPreferencesResponse:
    """Clamp and upsert workout preferences inside HealthRecord."""
    dur = _clamp_duration(payload.preferred_duration_minutes)
    impact = (payload.preferred_impact or "LOW").upper()
    if impact not in ALLOWED_IMPACT:
        raise AppError(400, "Invalid preferredImpact")
    equipment = (payload.equipment or "NONE").upper()
    if equipment not in ALLOWED_EQUIPMENT:
        raise AppError(400, "Invalid equipment")
    auto_post = True if payload.auto_post_check_in is None else payload.auto_post_check_in

    now = utcnow()
    now_iso = now.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    metadata: dict[str, Any] = {
        "metric": "workout_preferences",
        "summaryOnly": True,
        "preferredDurationMinutes": dur,
        "preferredImpact": impact,
        "equipment": equipment,
        "autoPostCheckIn": auto_post,
        "updatedAt": now_iso,
    }

    conn_id = await _upsert_workout_connection(
        session,
        user_id=user_id,
        device_install_id=DEFAULT_WIDGET_DEVICE_ID,
        now=now,
    )
    batch = HealthSyncBatch(
        connection_id=conn_id,
        started_at=now,
        completed_at=now,
        status=SyncBatchStatus.COMPLETED,
        records_received=1,
        created_at=now,
        updated_at=now,
    )
    session.add(batch)
    await session.flush()

    rec_stmt = (
        pg_insert(HealthRecord)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            connection_id=conn_id,
            sync_batch_id=batch.id,
            external_record_id=WORKOUT_PREFERENCES_EXTERNAL_ID,
            type=HealthRecordType.WORKOUT,
            start_time=now,
            end_time=now,
            value=Decimal(dur),
            unit="minute",
            source_app=DEFAULT_WIDGET_DEVICE_ID,
            metadata_json=metadata,
            source_updated_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[HealthRecord.connection_id, HealthRecord.external_record_id, HealthRecord.type],
            set_={
                "syncBatchId": batch.id,
                "startTime": now,
                "endTime": now,
                "value": Decimal(dur),
                "metadata": metadata,
                "sourceUpdatedAt": now,
                "updatedAt": now,
            },
        )
    )
    await session.execute(rec_stmt)
    await session.commit()

    return WorkoutPreferencesResponse(
        preferred_duration_minutes=dur,
        preferred_impact=impact,
        equipment=equipment,
        auto_post_check_in=auto_post,
        updated_at=now,
    )


def _workout_session_filter(user_id: uuid.UUID) -> Any:
    return and_(
        HealthRecord.user_id == user_id,
        HealthRecord.type == HealthRecordType.WORKOUT,
        HealthRecord.external_record_id != WORKOUT_PREFERENCES_EXTERNAL_ID,
        or_(
            HealthRecord.external_record_id.startswith(WORKOUT_SESSION_PREFIX),
            HealthRecord.metadata_json["metric"].astext == "workout_session",
        ),
    )


def _extract_workout_title(meta: dict[str, Any]) -> str:
    wp = meta.get("workoutPlan")
    if isinstance(wp, dict):
        title = wp.get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
    return "Workout Session"


async def get_today_workouts(session: AsyncSession, user_id: uuid.UUID) -> TodayWorkoutsResponse:
    """List UTC-today workout sessions and sum durationMinutes."""
    day_start = utc_day_start()
    day_end = day_start + timedelta(days=1)

    rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    _workout_session_filter(user_id),
                    HealthRecord.start_time >= day_start,
                    HealthRecord.start_time < day_end,
                )
                .order_by(HealthRecord.start_time.desc())
            )
        ).all()
    )

    items: list[TodayWorkoutItemSchema] = []
    total_minutes = 0
    for row in rows:
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}
        dur_raw = meta.get("totalDurationMinutes")
        if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool):
            dur_mins = round(float(dur_raw))
        elif row.value is not None:
            dur_mins = round(float(row.value))
        else:
            dur_mins = 0
        total_minutes += dur_mins

        session_id = row.external_record_id.removeprefix(WORKOUT_SESSION_PREFIX)

        completed_ex = meta.get("completedExercises")
        total_ex = meta.get("totalExercises")
        feedback = meta.get("feedback")
        rpe = meta.get("rpeRating")

        items.append(
            TodayWorkoutItemSchema(
                id=row.id,
                session_id=session_id,
                title=_extract_workout_title(meta),
                duration_minutes=dur_mins,
                completed_exercises=int(completed_ex) if isinstance(completed_ex, (int, float)) else 0,
                total_exercises=int(total_ex) if isinstance(total_ex, (int, float)) else 0,
                feedback=str(feedback) if isinstance(feedback, str) else None,
                rpe_rating=int(rpe) if isinstance(rpe, (int, float)) and not isinstance(rpe, bool) else None,
                started_at=row.start_time,
                completed_at=row.end_time,
            )
        )

    return TodayWorkoutsResponse(workouts=items, total_minutes=total_minutes)


async def get_workout_history_summary(
    session: AsyncSession,
    user_id: uuid.UUID,
    *,
    window_days: int = 30,
) -> WorkoutHistoryResponse:
    """Compute workout adherence averages and streakDays via shared core.timeutil helper (F21)."""
    clamped_window = min(max(window_days, 1), 365)
    now = timeutil.utc_now()
    cutoff = now - timedelta(days=clamped_window)

    rows = list(
        (
            await session.scalars(
                select(HealthRecord)
                .where(
                    _workout_session_filter(user_id),
                    HealthRecord.start_time >= cutoff,
                )
                .order_by(HealthRecord.start_time.desc())
            )
        ).all()
    )

    sessions_count = len(rows)
    if sessions_count == 0:
        return WorkoutHistoryResponse(
            window_days=clamped_window,
            sessions=0,
            avg_completion_rate=0,
            avg_duration_minutes=0,
            last_feedback=None,
            streak_days=0,
        )

    completion_rates: list[float] = []
    durations: list[float] = []
    active_days: set[str] = set()
    last_feedback: str | None = None

    for idx, row in enumerate(rows):
        active_days.add(day_key(row.start_time))
        meta = row.metadata_json if isinstance(row.metadata_json, dict) else {}

        if idx == 0 and isinstance(meta.get("feedback"), str):
            last_feedback = meta["feedback"]

        dur = meta.get("totalDurationMinutes")
        if isinstance(dur, (int, float)) and not isinstance(dur, bool):
            durations.append(float(dur))
        elif row.value is not None:
            durations.append(float(row.value))
        else:
            durations.append(0.0)

        comp = meta.get("completedExercises")
        tot = meta.get("totalExercises")
        if (
            isinstance(comp, (int, float))
            and isinstance(tot, (int, float))
            and not isinstance(comp, bool)
            and not isinstance(tot, bool)
            and tot > 0
        ):
            completion_rates.append(min(max(float(comp) / float(tot), 0.0), 1.0))

    avg_comp = round(sum(completion_rates) / len(completion_rates), 4) if completion_rates else 0.0
    avg_dur = round(sum(durations) / len(durations), 2) if durations else 0.0
    streak = current_streak(active_days, now=now)

    return WorkoutHistoryResponse(
        window_days=clamped_window,
        sessions=sessions_count,
        avg_completion_rate=_number_or_float(avg_comp),
        avg_duration_minutes=_number_or_float(avg_dur),
        last_feedback=last_feedback,
        streak_days=streak,
    )


async def list_exercise_media_catalog(session: AsyncSession) -> list[ExerciseMediaResponse]:
    """Return ExerciseMedia catalog sorted alphabetically by displayName."""
    rows = list((await session.scalars(select(ExerciseMedia).order_by(ExerciseMedia.display_name.asc()))).all())
    return [
        ExerciseMediaResponse(
            id=row.id,
            normalized_name=row.normalized_name,
            display_name=row.display_name,
            thumbnail_label=row.thumbnail_label,
            media_url=row.media_url,
            media_type=row.media_type,
            gif_url=row.gif_url,
            video_url=row.video_url,
            demo_url=row.demo_url,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


def _build_session_metadata(payload: WorkoutSessionSummaryRequest, duration_minutes: int) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "metric": "workout_session",
        "summaryOnly": True,
        "totalDurationMinutes": duration_minutes,
    }
    if payload.completed_exercises is not None:
        meta["completedExercises"] = max(0, payload.completed_exercises)
    if payload.total_exercises is not None:
        meta["totalExercises"] = max(0, payload.total_exercises)
    if payload.feedback is not None:
        meta["feedback"] = payload.feedback
    if payload.rpe_rating is not None:
        meta["rpeRating"] = payload.rpe_rating
    if payload.workout_plan is not None:
        meta["workoutPlan"] = payload.workout_plan
    if payload.exercises is not None:
        meta["exercises"] = payload.exercises
    if payload.notes is not None:
        meta["notes"] = payload.notes
    return meta


async def log_workout_session_summary(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    payload: WorkoutSessionSummaryRequest,
) -> WorkoutLogResponse | WorkoutDedupLogResponse:
    """Log or deduplicate a workout session in HealthRecord + HealthSyncBatch."""
    raw_duration = payload.total_duration_minutes if payload.total_duration_minutes is not None else payload.duration_minutes
    if raw_duration is None or not math.isfinite(raw_duration) or raw_duration < 0:
        raise AppError(400, "totalDurationMinutes must be a non-negative number")
    duration_minutes = max(0, round(raw_duration))

    if payload.feedback is not None and payload.feedback not in ALLOWED_FEEDBACK:
        raise AppError(400, "Invalid feedback value")

    explicit_start = _parse_optional_iso(payload.started_at, "startedAt")
    explicit_end = _parse_optional_iso(payload.completed_at, "completedAt")

    now = utcnow()
    device_install_id = (payload.device_install_id or "").strip() or DEFAULT_WIDGET_DEVICE_ID
    source_app = (payload.source_app or "").strip() or DEFAULT_WIDGET_DEVICE_ID
    session_key = (payload.session_id or "").strip() or str(uuid.uuid4())
    external_record_id = f"{WORKOUT_SESSION_PREFIX}{session_key}"
    new_meta = _build_session_metadata(payload, duration_minutes)

    conn_id = await _upsert_workout_connection(
        session,
        user_id=user_id,
        device_install_id=device_install_id,
        now=now,
    )

    existing = await session.scalar(
        select(HealthRecord)
        .where(
            HealthRecord.connection_id == conn_id,
            HealthRecord.external_record_id == external_record_id,
            HealthRecord.type == HealthRecordType.WORKOUT,
        )
        .limit(1)
    )
    if existing is not None:
        existing_meta = existing.metadata_json if isinstance(existing.metadata_json, dict) else {}
        same_meta = json.dumps(existing_meta, sort_keys=True) == json.dumps(new_meta, sort_keys=True)
        same_dur = round(float(existing.value or 0)) == duration_minutes
        same_start = explicit_start is None or existing.start_time.replace(tzinfo=UTC) == explicit_start
        same_end = explicit_end is None or (
            existing.end_time is not None and existing.end_time.replace(tzinfo=UTC) == explicit_end
        )
        if same_meta and same_dur and same_start and same_end:
            await session.commit()
            return WorkoutDedupLogResponse(
                success=True,
                record_id=existing.id,
                connection_id=existing.connection_id,
                sync_batch_id=existing.sync_batch_id,
                saved_at=now,
                deduplicated=True,
            )

    end_time = explicit_end or now
    start_time = explicit_start or (end_time - timedelta(minutes=duration_minutes))

    batch = HealthSyncBatch(
        connection_id=conn_id,
        started_at=now,
        completed_at=now,
        status=SyncBatchStatus.COMPLETED,
        records_received=1,
        created_at=now,
        updated_at=now,
    )
    session.add(batch)
    await session.flush()

    rec_stmt = (
        pg_insert(HealthRecord)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            connection_id=conn_id,
            sync_batch_id=batch.id,
            external_record_id=external_record_id,
            type=HealthRecordType.WORKOUT,
            start_time=start_time,
            end_time=end_time,
            value=Decimal(duration_minutes),
            unit="minute",
            source_app=source_app,
            metadata_json=new_meta,
            source_updated_at=now,
            created_at=now,
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[HealthRecord.connection_id, HealthRecord.external_record_id, HealthRecord.type],
            set_={
                "syncBatchId": batch.id,
                "startTime": start_time,
                "endTime": end_time,
                "value": Decimal(duration_minutes),
                "sourceApp": source_app,
                "metadata": new_meta,
                "sourceUpdatedAt": now,
                "updatedAt": now,
            },
        )
        .returning(HealthRecord.id)
    )
    record_id = (await session.execute(rec_stmt)).scalar_one()
    await session.commit()

    return WorkoutLogResponse(
        success=True,
        record_id=record_id,
        connection_id=conn_id,
        sync_batch_id=batch.id,
        saved_at=now,
    )
