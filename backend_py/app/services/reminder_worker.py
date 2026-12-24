from __future__ import annotations

import datetime as dt
import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core import timeutil
from app.models.enums import NotificationDeliveryStatus, NotificationType
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.user import User
from app.services.notification_adapters import (
    ConsoleNotificationDispatcher,
    NotificationDispatcher,
    NotificationJobData,
    build_supportive_message,
    safe_dispatch,
)
from app.services.notifications import (
    daily_dedupe_key,
    local_wall_time_to_utc,
    make_job_id,
    node_weekday,
    resolve_zoneinfo,
    weekly_dedupe_key,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkerTickStats:
    """Structured telemetry counters emitted after one reminder worker tick."""

    scanned_users: int = 0
    sent_daily: int = 0
    sent_weekly: int = 0
    failed: int = 0
    skipped_dedupe: int = 0
    skipped_not_due: int = 0
    skipped_deactivated: int = 0
    errors: int = 0


def _iso_ms_z(value_dt: dt.datetime) -> str:
    return value_dt.astimezone(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


async def _dispatch_and_record_if_absent(
    session: AsyncSession,
    *,
    user_uuid: uuid.UUID,
    notif_type: NotificationType,
    job: NotificationJobData,
    dedupe_key: str,
    scheduled_at_utc: dt.datetime,
    dispatcher: NotificationDispatcher,
) -> tuple[str, NotificationDeliveryStatus]:
    """Return ('dedupe'|'sent'|'failed', status) after atomic dedupe check inside locked user tx."""
    existing = await session.scalar(
        select(NotificationDispatchLog.id).where(
            NotificationDispatchLog.dedupe_key == dedupe_key,
            NotificationDispatchLog.status == NotificationDeliveryStatus.SENT,
        )
    )
    if existing is not None:
        return "dedupe", NotificationDeliveryStatus.SENT

    dispatch = await safe_dispatch(dispatcher, job)
    disp_dt = dt.datetime.fromisoformat(dispatch.dispatched_at_utc)
    now_naive = disp_dt.astimezone(dt.UTC).replace(tzinfo=None)
    sched_naive = scheduled_at_utc.astimezone(dt.UTC).replace(tzinfo=None)

    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = pg_insert(NotificationDispatchLog).values(
        id=uuid.uuid4(),
        user_id=user_uuid,
        type=notif_type,
        status=NotificationDeliveryStatus.SENT if dispatch.delivered else NotificationDeliveryStatus.FAILED,
        channel="IN_APP",
        scheduled_at_utc=sched_naive,
        dispatched_at_utc=now_naive,
        dedupe_key=dedupe_key if dispatch.delivered else None,
        payload={**job.payload, "message": build_supportive_message(job.type)},
        reason=None if dispatch.delivered else dispatch.message,
        created_at=now_naive,
        updated_at=now_naive,
    )
    if dispatch.delivered:
        stmt = stmt.on_conflict_do_nothing(index_elements=[NotificationDispatchLog.dedupe_key])
    returning_stmt = stmt.returning(NotificationDispatchLog.id)
    inserted = (await session.execute(returning_stmt)).scalar_one_or_none()
    if dispatch.delivered:
        return ("sent" if inserted is not None else "dedupe"), NotificationDeliveryStatus.SENT
    return "failed", NotificationDeliveryStatus.FAILED


async def _process_single_user(
    session: AsyncSession,
    *,
    user_uuid: uuid.UUID,
    now_utc: dt.datetime,
    dispatcher: NotificationDispatcher,
) -> dict[str, int]:
    """Process one user's due daily and weekly reminders inside a user-row locked transaction."""
    counts = {
        "sent_daily": 0,
        "sent_weekly": 0,
        "failed": 0,
        "skipped_dedupe": 0,
        "skipped_not_due": 0,
        "skipped_deactivated": 0,
    }
    user = await session.scalar(select(User).where(User.id == user_uuid).with_for_update().limit(1))
    if user is None or user.deactivated_at is not None:
        counts["skipped_deactivated"] += 1
        return counts

    settings_row = await session.scalar(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id == user_uuid).limit(1)
    )
    if settings_row is None:
        return counts

    tz, tz_name, _ = resolve_zoneinfo(settings_row.timezone)
    local_now = now_utc.astimezone(tz)
    local_date = local_now.date()
    uid_str = str(user_uuid)

    if settings_row.daily_check_in_reminder:
        daily_hr = settings_row.daily_reminder_hour_local
        if 0 <= daily_hr <= 23:
            due_daily_utc = local_wall_time_to_utc(local_date, daily_hr, 0, tz)
            if now_utc >= due_daily_utc:
                job = NotificationJobData(
                    job_id=make_job_id(uid_str, "DAILY_CHECK_IN_REMINDER", due_daily_utc),
                    user_id=uid_str,
                    type="DAILY_CHECK_IN_REMINDER",
                    scheduled_at_utc=_iso_ms_z(due_daily_utc),
                    timezone=tz_name,
                    payload={"kind": "daily-check-in", "supportiveTone": True},
                )
                outcome, _ = await _dispatch_and_record_if_absent(
                    session,
                    user_uuid=user_uuid,
                    notif_type=NotificationType.DAILY_CHECK_IN_REMINDER,
                    job=job,
                    dedupe_key=daily_dedupe_key(uid_str, local_date),
                    scheduled_at_utc=due_daily_utc,
                    dispatcher=dispatcher,
                )
                if outcome == "sent":
                    counts["sent_daily"] += 1
                elif outcome == "dedupe":
                    counts["skipped_dedupe"] += 1
                else:
                    counts["failed"] += 1
            else:
                counts["skipped_not_due"] += 1
        else:
            logger.warning("Skipping daily reminder for userId=%s due to out-of-range hour=%s", uid_str, daily_hr)

    if settings_row.weekly_reflection:
        weekly_day = settings_row.weekly_reflection_day_local
        weekly_hr = settings_row.weekly_reflection_hour_local
        if 0 <= weekly_day <= 6 and 0 <= weekly_hr <= 23:
            days_since = (node_weekday(local_date) - weekly_day) % 7
            scheduled_local_date = local_date - dt.timedelta(days=days_since)
            due_weekly_utc = local_wall_time_to_utc(scheduled_local_date, weekly_hr, 0, tz)
            if now_utc >= due_weekly_utc:
                w_key = weekly_dedupe_key(uid_str, scheduled_local_date)
                w_job = NotificationJobData(
                    job_id=make_job_id(uid_str, "WEEKLY_REFLECTION", due_weekly_utc),
                    user_id=uid_str,
                    type="WEEKLY_REFLECTION",
                    scheduled_at_utc=_iso_ms_z(due_weekly_utc),
                    timezone=tz_name,
                    payload={"kind": "weekly-reflection", "supportiveTone": True},
                )
                w_outcome, _ = await _dispatch_and_record_if_absent(
                    session,
                    user_uuid=user_uuid,
                    notif_type=NotificationType.WEEKLY_REFLECTION,
                    job=w_job,
                    dedupe_key=w_key,
                    scheduled_at_utc=due_weekly_utc,
                    dispatcher=dispatcher,
                )
                if w_outcome == "sent":
                    counts["sent_weekly"] += 1
                elif w_outcome == "dedupe":
                    counts["skipped_dedupe"] += 1
                else:
                    counts["failed"] += 1
            else:
                counts["skipped_not_due"] += 1
        else:
            logger.warning(
                "Skipping weekly reflection for userId=%s due to invalid schedule day=%s hour=%s",
                uid_str,
                weekly_day,
                weekly_hr,
            )

    await session.commit()
    return counts


async def run_reminder_tick(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    dispatcher: NotificationDispatcher | None = None,
    batch_size: int = 100,
    now_utc: dt.datetime | None = None,
) -> WorkerTickStats:
    """Scan opted-in active users in bounded keyset batches and dispatch due reminders."""
    eff_dispatcher = dispatcher or ConsoleNotificationDispatcher()
    raw_now = now_utc or timeutil.utc_now()
    aware_now = raw_now.replace(tzinfo=dt.UTC) if raw_now.tzinfo is None else raw_now.astimezone(dt.UTC)
    bounded_batch = min(max(batch_size, 1), 1000)

    totals: dict[str, int] = {
        "scanned_users": 0,
        "sent_daily": 0,
        "sent_weekly": 0,
        "failed": 0,
        "skipped_dedupe": 0,
        "skipped_not_due": 0,
        "skipped_deactivated": 0,
        "errors": 0,
    }
    last_user_id: uuid.UUID | None = None

    while True:
        async with session_factory() as scan_session:
            stmt = (
                select(UserNotificationSettings.user_id)
                .join(User, User.id == UserNotificationSettings.user_id)
                .where(
                    User.deactivated_at.is_(None),
                    or_(
                        UserNotificationSettings.daily_check_in_reminder.is_(True),
                        UserNotificationSettings.weekly_reflection.is_(True),
                    ),
                )
            )
            if last_user_id is not None:
                stmt = stmt.where(UserNotificationSettings.user_id > last_user_id)
            stmt = stmt.order_by(UserNotificationSettings.user_id.asc()).limit(bounded_batch)
            candidate_ids = list((await scan_session.scalars(stmt)).all())

        if not candidate_ids:
            break

        last_user_id = candidate_ids[-1]
        for uid in candidate_ids:
            totals["scanned_users"] += 1
            try:
                async with session_factory() as user_session:
                    per_user = await _process_single_user(
                        user_session,
                        user_uuid=uid,
                        now_utc=aware_now,
                        dispatcher=eff_dispatcher,
                    )
                for key, delta in per_user.items():
                    totals[key] += delta
            except Exception as exc:  # noqa: BLE001 — isolate per-user failures across tick
                totals["errors"] += 1
                logger.warning(
                    "Reminder worker isolated error userId=%s errType=%s",
                    uid,
                    type(exc).__name__,
                )

        if len(candidate_ids) < bounded_batch:
            break

    return WorkerTickStats(**totals)


def format_tick_summary(stats: WorkerTickStats) -> dict[str, Any]:
    return {
        "scannedUsers": stats.scanned_users,
        "sentDaily": stats.sent_daily,
        "sentWeekly": stats.sent_weekly,
        "failed": stats.failed,
        "skippedDedupe": stats.skipped_dedupe,
        "skippedNotDue": stats.skipped_not_due,
        "skippedDeactivated": stats.skipped_deactivated,
        "errors": stats.errors,
    }
