from __future__ import annotations

import datetime as dt
import logging
import math
import re
import secrets
import uuid
from dataclasses import dataclass
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import timeutil
from app.core.errors import AppError
from app.models.enums import NotificationDeliveryStatus, NotificationType
from app.models.notification import NotificationDispatchLog, UserNotificationSettings
from app.models.user import User
from app.schemas.notifications import (
    NotificationDispatchLogItemSchema,
    NotificationsInboxResponse,
)
from app.services.notification_adapters import (
    ConsoleNotificationDispatcher,
    NotificationDispatcher,
    NotificationDispatchResultData,
    NotificationJobData,
    SchedulerNotificationType,
    build_supportive_message,
    safe_dispatch,
)

logger = logging.getLogger(__name__)

REPLY_WINDOW_SECONDS = 3600
MAX_REPLIES_PER_HOUR = 3


@dataclass(frozen=True, slots=True)
class NotificationOptIn:
    daily_check_in_reminder: bool
    weekly_reflection: bool
    community_replies: bool


@dataclass(frozen=True, slots=True)
class NotificationSchedulePref:
    timezone: str
    daily_reminder_hour_local: int
    weekly_reflection_day_local: int
    weekly_reflection_hour_local: int


@dataclass(frozen=True, slots=True)
class NotificationProfile:
    user_id: str
    opt_in: NotificationOptIn
    schedule: NotificationSchedulePref


def _iso_ms_z(value_dt: dt.datetime) -> str:
    return value_dt.astimezone(dt.UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def is_valid_timezone(timezone: str) -> bool:
    """Validate an IANA timezone string using stdlib ZoneInfo (tzdata)."""
    if not isinstance(timezone, str):
        return False
    cleaned = timezone.strip()
    if not cleaned:
        return False
    try:
        ZoneInfo(cleaned)
        return True
    except (ZoneInfoNotFoundError, ValueError, KeyError):
        return False


def resolve_zoneinfo(timezone: str | None) -> tuple[ZoneInfo, str, bool]:
    """Resolve stored timezone to ZoneInfo, logging WARNING and falling back safely to UTC."""
    if isinstance(timezone, str):
        cleaned = timezone.strip()
        if cleaned:
            try:
                return ZoneInfo(cleaned), cleaned, False
            except (ZoneInfoNotFoundError, ValueError, KeyError):
                pass
    logger.warning("Invalid or missing user timezone %r; falling back safely to UTC", timezone)
    return ZoneInfo("UTC"), "UTC", True


def node_weekday(target_date: dt.date) -> int:
    """Convert Python date weekday (0=Mon..6=Sun) to Node/JS weekday (0=Sun..6=Sat)."""
    return (target_date.weekday() + 1) % 7


def local_wall_time_to_utc(
    target_date: dt.date,
    hour: int,
    minute: int,
    tz: ZoneInfo,
) -> dt.datetime:
    """Convert local wall clock time on target_date into UTC (fold=0 matches Node DST transitions)."""
    local_dt = dt.datetime(
        target_date.year,
        target_date.month,
        target_date.day,
        hour,
        minute,
        0,
        tzinfo=tz,
        fold=0,
    )
    return local_dt.astimezone(dt.UTC)


def make_job_id(user_id: str, notification_type: SchedulerNotificationType, at_utc: dt.datetime) -> str:
    compact = re.sub(r"[^0-9]", "", _iso_ms_z(at_utc))[:14]
    return f"{notification_type}:{user_id}:{compact}"


def daily_dedupe_key(user_id: str, local_date: dt.date) -> str:
    """Unified daily reminder dedupeKey shared by dispatchNow and the background worker."""
    return f"DAILY_CHECK_IN_REMINDER:{user_id}:{local_date.isoformat()}"


def weekly_dedupe_key(user_id: str, local_date: dt.date) -> str:
    """Unified ISO-week reflection dedupeKey: WEEKLY_REFLECTION:{userId}:{iso_year}-W{iso_week}."""
    iso = local_date.isocalendar()
    return f"WEEKLY_REFLECTION:{user_id}:{iso.year}-W{iso.week:02d}"


def next_daily_utc(now_utc: dt.datetime, timezone: str, hour_local: int) -> dt.datetime:
    """Compute the next daily occurrence at hour_local:00 in the user's IANA timezone."""
    tz = ZoneInfo(timezone.strip())
    aware_now = now_utc.replace(tzinfo=dt.UTC) if now_utc.tzinfo is None else now_utc.astimezone(dt.UTC)
    local_now = aware_now.astimezone(tz)
    target_date = local_now.date()
    if local_now.hour >= hour_local:
        target_date = target_date + dt.timedelta(days=1)
    return local_wall_time_to_utc(target_date, hour_local, 0, tz)


def next_weekly_utc(
    now_utc: dt.datetime,
    timezone: str,
    weekday_local: int,
    hour_local: int,
) -> dt.datetime:
    """Compute next weekly occurrence (0=Sun..6=Sat) at hour_local:00 in the user's IANA timezone."""
    tz = ZoneInfo(timezone.strip())
    aware_now = now_utc.replace(tzinfo=dt.UTC) if now_utc.tzinfo is None else now_utc.astimezone(dt.UTC)
    local_now = aware_now.astimezone(tz)
    current_wd = node_weekday(local_now.date())
    day_delta = weekday_local - current_wd
    if day_delta < 0:
        day_delta += 7
    if day_delta == 0 and local_now.hour >= hour_local:
        day_delta = 7
    target_date = local_now.date() + dt.timedelta(days=day_delta)
    return local_wall_time_to_utc(target_date, hour_local, 0, tz)


class NotificationSchedulerService:
    """Timezone-aware notification scheduler matching Node NotificationSchedulerService."""

    def __init__(self, dispatcher: NotificationDispatcher | None = None) -> None:
        self._dispatcher: NotificationDispatcher = dispatcher or ConsoleNotificationDispatcher()

    def build_daily_check_in_reminder_job(
        self,
        profile: NotificationProfile,
        now_utc: dt.datetime | None = None,
    ) -> NotificationJobData | None:
        if not profile.opt_in.daily_check_in_reminder:
            return None
        if not is_valid_timezone(profile.schedule.timezone):
            raise AppError(400, "Invalid timezone")
        if profile.schedule.daily_reminder_hour_local < 0 or profile.schedule.daily_reminder_hour_local > 23:
            raise AppError(400, "dailyReminderHourLocal must be an integer between 0 and 23")

        now = now_utc or timeutil.utc_now()
        tz_name = profile.schedule.timezone.strip()
        at_utc = next_daily_utc(now, tz_name, profile.schedule.daily_reminder_hour_local)
        return NotificationJobData(
            job_id=make_job_id(profile.user_id, "DAILY_CHECK_IN_REMINDER", at_utc),
            user_id=profile.user_id,
            type="DAILY_CHECK_IN_REMINDER",
            scheduled_at_utc=_iso_ms_z(at_utc),
            timezone=tz_name,
            payload={"kind": "daily-check-in", "supportiveTone": True, "optIn": True},
        )

    def build_scheduled_jobs(
        self,
        profile: NotificationProfile,
        now_utc: dt.datetime | None = None,
    ) -> list[NotificationJobData]:
        if not is_valid_timezone(profile.schedule.timezone):
            raise AppError(400, "Invalid timezone")
        if profile.schedule.daily_reminder_hour_local < 0 or profile.schedule.daily_reminder_hour_local > 23:
            raise AppError(400, "dailyReminderHourLocal must be an integer between 0 and 23")
        if profile.schedule.weekly_reflection_hour_local < 0 or profile.schedule.weekly_reflection_hour_local > 23:
            raise AppError(400, "weeklyReflectionHourLocal must be an integer between 0 and 23")

        now = now_utc or timeutil.utc_now()
        tz_name = profile.schedule.timezone.strip()
        jobs: list[NotificationJobData] = []
        if profile.opt_in.daily_check_in_reminder:
            at_utc = next_daily_utc(now, tz_name, profile.schedule.daily_reminder_hour_local)
            jobs.append(
                NotificationJobData(
                    job_id=make_job_id(profile.user_id, "DAILY_CHECK_IN_REMINDER", at_utc),
                    user_id=profile.user_id,
                    type="DAILY_CHECK_IN_REMINDER",
                    scheduled_at_utc=_iso_ms_z(at_utc),
                    timezone=tz_name,
                    payload={"kind": "daily-check-in", "supportiveTone": True},
                )
            )
        if profile.opt_in.weekly_reflection:
            at_utc = next_weekly_utc(
                now,
                tz_name,
                profile.schedule.weekly_reflection_day_local,
                profile.schedule.weekly_reflection_hour_local,
            )
            jobs.append(
                NotificationJobData(
                    job_id=make_job_id(profile.user_id, "WEEKLY_REFLECTION", at_utc),
                    user_id=profile.user_id,
                    type="WEEKLY_REFLECTION",
                    scheduled_at_utc=_iso_ms_z(at_utc),
                    timezone=tz_name,
                    payload={"kind": "weekly-reflection", "supportiveTone": True},
                )
            )
        jobs.sort(key=lambda item: item.scheduled_at_utc)
        return jobs

    def build_community_reply_job(
        self,
        *,
        user_id: str,
        reply_count: int,
        latest_reply_at_utc: str | None,
        timezone: str | None,
        now_utc: dt.datetime | None = None,
    ) -> NotificationJobData:
        _, tz_name, _ = resolve_zoneinfo(timezone)
        now = now_utc or timeutil.utc_now()
        aware_now = now.replace(tzinfo=dt.UTC) if now.tzinfo is None else now.astimezone(dt.UTC)
        scheduled = aware_now + dt.timedelta(minutes=2)
        return NotificationJobData(
            job_id=make_job_id(user_id, "COMMUNITY_REPLIES", scheduled),
            user_id=user_id,
            type="COMMUNITY_REPLIES",
            scheduled_at_utc=_iso_ms_z(scheduled),
            timezone=tz_name,
            payload={
                "kind": "community-replies",
                "replyCount": reply_count,
                "latestReplyAtUtc": latest_reply_at_utc,
                "supportiveTone": True,
            },
        )

    async def dispatch_jobs(self, jobs: list[NotificationJobData]) -> list[NotificationDispatchResultData]:
        ordered = sorted(jobs, key=lambda item: item.scheduled_at_utc)
        return [await safe_dispatch(self._dispatcher, job) for job in ordered]


def _validate_opt_in_and_schedule(raw_body: Any) -> tuple[NotificationOptIn, NotificationSchedulePref, bool, Any]:
    if not isinstance(raw_body, dict):
        raise AppError(400, "optIn and schedule are required")

    raw_opt_in = raw_body.get("optIn")
    raw_sched = raw_body.get("schedule")
    if not isinstance(raw_opt_in, dict) or not isinstance(raw_sched, dict):
        raise AppError(400, "optIn and schedule are required")

    for bool_field in ("dailyCheckInReminder", "weeklyReflection", "communityReplies"):
        if type(raw_opt_in.get(bool_field)) is not bool:
            raise AppError(400, f"optIn.{bool_field} must be a boolean")

    tz_raw = raw_sched.get("timezone")
    if not isinstance(tz_raw, str) or not is_valid_timezone(tz_raw):
        raise AppError(400, "Invalid timezone")

    daily_hr = raw_sched.get("dailyReminderHourLocal")
    if type(daily_hr) is not int or daily_hr < 0 or daily_hr > 23:
        raise AppError(400, "dailyReminderHourLocal must be an integer between 0 and 23")

    weekly_day = raw_sched.get("weeklyReflectionDayLocal")
    if type(weekly_day) is not int or weekly_day < 0 or weekly_day > 6:
        raise AppError(400, "weeklyReflectionDayLocal must be an integer between 0 and 6")

    weekly_hr = raw_sched.get("weeklyReflectionHourLocal")
    if type(weekly_hr) is not int or weekly_hr < 0 or weekly_hr > 23:
        raise AppError(400, "weeklyReflectionHourLocal must be an integer between 0 and 23")

    dispatch_now_raw = raw_body.get("dispatchNow")
    if dispatch_now_raw is not None and type(dispatch_now_raw) is not bool:
        raise AppError(400, "dispatchNow must be a boolean")

    opt_in = NotificationOptIn(
        daily_check_in_reminder=raw_opt_in["dailyCheckInReminder"],
        weekly_reflection=raw_opt_in["weeklyReflection"],
        community_replies=raw_opt_in["communityReplies"],
    )
    schedule = NotificationSchedulePref(
        timezone=tz_raw.strip(),
        daily_reminder_hour_local=daily_hr,
        weekly_reflection_day_local=weekly_day,
        weekly_reflection_hour_local=weekly_hr,
    )
    return opt_in, schedule, bool(dispatch_now_raw), raw_body.get("userId")


async def _atomic_insert_sent_or_log(
    session: AsyncSession,
    *,
    user_uuid: uuid.UUID,
    notif_type: NotificationType,
    status: NotificationDeliveryStatus,
    scheduled_at_utc: dt.datetime,
    dispatched_at_utc: dt.datetime,
    dedupe_key: str | None,
    payload: dict[str, Any] | None,
    reason: str | None,
    channel: str = "IN_APP",
) -> bool:
    """Insert NotificationDispatchLog atomically; return True if row inserted, False on dedupeKey conflict."""
    now_naive = dispatched_at_utc.astimezone(dt.UTC).replace(tzinfo=None)
    sched_naive = scheduled_at_utc.astimezone(dt.UTC).replace(tzinfo=None)
    stmt = pg_insert(NotificationDispatchLog).values(
        id=uuid.uuid4(),
        user_id=user_uuid,
        type=notif_type,
        status=status,
        channel=channel,
        scheduled_at_utc=sched_naive,
        dispatched_at_utc=now_naive,
        dedupe_key=dedupe_key,
        payload=payload,
        reason=reason,
        created_at=now_naive,
        updated_at=now_naive,
    )
    if dedupe_key is not None:
        stmt = stmt.on_conflict_do_nothing(index_elements=[NotificationDispatchLog.dedupe_key])
    returning_stmt = stmt.returning(NotificationDispatchLog.id)
    inserted_id = (await session.execute(returning_stmt)).scalar_one_or_none()
    return inserted_id is not None


async def schedule_daily_check_in(
    session: AsyncSession,
    *,
    authenticated_user_id: str,
    raw_body: Any,
    dispatcher: NotificationDispatcher | None = None,
) -> dict[str, Any]:
    """Port POST /api/notifications/daily-check-in/schedule with atomic dedupe and pre-DB validation."""
    if isinstance(raw_body, dict) and "userId" in raw_body and raw_body["userId"] is not None:
        req_user_id = raw_body["userId"]
        if req_user_id == "":
            raise AppError(400, "Invalid userId")
        if req_user_id != authenticated_user_id:
            raise AppError(403, "userId does not match authenticated user")

    opt_in, schedule, dispatch_now, _ = _validate_opt_in_and_schedule(raw_body)
    user_uuid = uuid.UUID(authenticated_user_id)
    now_utc = timeutil.utc_now()
    now_naive = now_utc.astimezone(dt.UTC).replace(tzinfo=None)

    await session.execute(
        pg_insert(UserNotificationSettings)
        .values(
            id=uuid.uuid4(),
            user_id=user_uuid,
            daily_check_in_reminder=opt_in.daily_check_in_reminder,
            weekly_reflection=opt_in.weekly_reflection,
            community_replies=opt_in.community_replies,
            timezone=schedule.timezone,
            daily_reminder_hour_local=schedule.daily_reminder_hour_local,
            weekly_reflection_day_local=schedule.weekly_reflection_day_local,
            weekly_reflection_hour_local=schedule.weekly_reflection_hour_local,
            created_at=now_naive,
            updated_at=now_naive,
        )
        .on_conflict_do_update(
            index_elements=[UserNotificationSettings.user_id],
            set_={
                "dailyCheckInReminder": opt_in.daily_check_in_reminder,
                "weeklyReflection": opt_in.weekly_reflection,
                "communityReplies": opt_in.community_replies,
                "timezone": schedule.timezone,
                "dailyReminderHourLocal": schedule.daily_reminder_hour_local,
                "weeklyReflectionDayLocal": schedule.weekly_reflection_day_local,
                "weeklyReflectionHourLocal": schedule.weekly_reflection_hour_local,
                "updatedAt": now_naive,
            },
        )
    )

    scheduler = NotificationSchedulerService(dispatcher=dispatcher)
    profile = NotificationProfile(user_id=authenticated_user_id, opt_in=opt_in, schedule=schedule)
    job = scheduler.build_daily_check_in_reminder_job(profile, now_utc=now_utc)
    if job is None:
        reason = "User is not opted in to daily check-in reminders."
        await _atomic_insert_sent_or_log(
            session,
            user_uuid=user_uuid,
            notif_type=NotificationType.DAILY_CHECK_IN_REMINDER,
            status=NotificationDeliveryStatus.SKIPPED,
            scheduled_at_utc=now_utc,
            dispatched_at_utc=now_utc,
            dedupe_key=None,
            payload=None,
            reason=reason,
        )
        await session.commit()
        return {"scheduled": False, "reason": reason}

    if dispatch_now:
        # Lock caller row and guard unified daily dedupeKey so repeat dispatchNow / worker never double-sends.
        await session.scalar(select(User.id).where(User.id == user_uuid).with_for_update())
        tz_obj = ZoneInfo(schedule.timezone)
        local_today = now_utc.astimezone(tz_obj).date()
        d_key = daily_dedupe_key(authenticated_user_id, local_today)

        existing = await session.scalar(
            select(NotificationDispatchLog).where(
                NotificationDispatchLog.dedupe_key == d_key,
                NotificationDispatchLog.status == NotificationDeliveryStatus.SENT,
            )
        )
        if existing is not None:
            await session.commit()
            dispatch_data = NotificationDispatchResultData(
                job_id=job.job_id,
                user_id=authenticated_user_id,
                type="DAILY_CHECK_IN_REMINDER",
                dispatched_at_utc=_iso_ms_z(existing.dispatched_at_utc.replace(tzinfo=dt.UTC)),
                delivered=True,
                message=build_supportive_message("DAILY_CHECK_IN_REMINDER"),
            )
            return {
                "scheduled": True,
                "job": job.to_dict(),
                "dispatched": dispatch_data.to_dict(),
            }

        dispatched = await scheduler.dispatch_jobs([job])
        dispatch = dispatched[0]
        sched_dt = dt.datetime.fromisoformat(job.scheduled_at_utc)
        disp_dt = dt.datetime.fromisoformat(dispatch.dispatched_at_utc)
        await _atomic_insert_sent_or_log(
            session,
            user_uuid=user_uuid,
            notif_type=NotificationType.DAILY_CHECK_IN_REMINDER,
            status=NotificationDeliveryStatus.SENT if dispatch.delivered else NotificationDeliveryStatus.FAILED,
            scheduled_at_utc=sched_dt,
            dispatched_at_utc=disp_dt,
            dedupe_key=d_key if dispatch.delivered else None,
            payload=job.payload,
            reason=None if dispatch.delivered else dispatch.message,
        )
        await session.commit()
        return {
            "scheduled": True,
            "job": job.to_dict(),
            "dispatched": dispatch.to_dict(),
        }

    await session.commit()
    return {
        "scheduled": True,
        "job": job.to_dict(),
        "dispatched": None,
    }


async def handle_reply_notification_event(
    session: AsyncSession,
    *,
    authenticated_user_id: str,
    raw_body: Any,
    dispatcher: NotificationDispatcher | None = None,
) -> dict[str, Any]:
    """Port POST /api/notifications/replies/event with strict UUID/target checks and FOR UPDATE lock."""
    if not isinstance(raw_body, dict):
        raise AppError(400, "targetUserId is required")

    raw_target = raw_body.get("targetUserId")
    if not isinstance(raw_target, str) or not raw_target:
        raise AppError(400, "targetUserId is required")

    if (
        "actorUserId" in raw_body
        and raw_body["actorUserId"] is not None
        and raw_body["actorUserId"] != authenticated_user_id
    ):
        raise AppError(403, "actorUserId does not match authenticated user")

    actor_id = authenticated_user_id.strip()
    target_trimmed = raw_target.strip()
    if not actor_id or not target_trimmed:
        return {"notified": False, "reason": "actorUserId and targetUserId are required"}

    try:
        target_uuid = uuid.UUID(target_trimmed)
    except ValueError as exc:
        raise AppError(400, "Invalid targetUserId") from exc

    if str(target_uuid) == actor_id:
        return {"notified": False, "reason": "Self-replies do not trigger notifications"}

    raw_reply_count = raw_body.get("replyCount")
    if raw_reply_count is None:
        reply_count = 1
    elif isinstance(raw_reply_count, bool) or not isinstance(raw_reply_count, (int, float)) or not math.isfinite(
        float(raw_reply_count)
    ):
        raise AppError(400, "replyCount must be a number")
    else:
        reply_count = max(1, math.floor(float(raw_reply_count)))

    raw_occurred = raw_body.get("occurredAtUtc")
    if raw_occurred is not None and not isinstance(raw_occurred, str):
        raise AppError(400, "occurredAtUtc must be a string")
    occurred_at_utc = raw_occurred

    # Lock target user row to serialize concurrent reply events against cooldown & hourly cap.
    target_user = await session.scalar(
        select(User).where(User.id == target_uuid).with_for_update().limit(1)
    )
    if target_user is None:
        raise AppError(404, "Target user not found")

    if target_user.deactivated_at is not None:
        await session.commit()
        return {"notified": False, "reason": "Target user account is deactivated"}

    settings_row = await session.scalar(
        select(UserNotificationSettings).where(UserNotificationSettings.user_id == target_uuid).limit(1)
    )
    event_payload: dict[str, Any] = {
        "actorUserId": actor_id,
        "replyCount": reply_count,
        "occurredAtUtc": occurred_at_utc,
    }
    now_utc = timeutil.utc_now()

    if settings_row is None or not settings_row.community_replies:
        reason = "Target user is not opted in for reply notifications"
        await _atomic_insert_sent_or_log(
            session,
            user_uuid=target_uuid,
            notif_type=NotificationType.COMMUNITY_REPLIES,
            status=NotificationDeliveryStatus.SKIPPED,
            scheduled_at_utc=now_utc,
            dispatched_at_utc=now_utc,
            dedupe_key=None,
            payload=event_payload,
            reason=reason,
        )
        await session.commit()
        return {"notified": False, "reason": reason}

    cooldown_seconds = max(1, settings_row.community_reply_cooldown_minutes) * 60
    last_sent_at = await session.scalar(
        select(NotificationDispatchLog.dispatched_at_utc)
        .where(
            NotificationDispatchLog.user_id == target_uuid,
            NotificationDispatchLog.type == NotificationType.COMMUNITY_REPLIES,
            NotificationDispatchLog.status == NotificationDeliveryStatus.SENT,
        )
        .order_by(desc(NotificationDispatchLog.dispatched_at_utc))
        .limit(1)
    )
    now_aware = now_utc.replace(tzinfo=dt.UTC) if now_utc.tzinfo is None else now_utc.astimezone(dt.UTC)
    if last_sent_at is not None:
        last_aware = (
            last_sent_at.replace(tzinfo=dt.UTC) if last_sent_at.tzinfo is None else last_sent_at.astimezone(dt.UTC)
        )
        if (now_aware - last_aware).total_seconds() < cooldown_seconds:
            reason = "Cooldown active to prevent spam"
            await _atomic_insert_sent_or_log(
                session,
                user_uuid=target_uuid,
                notif_type=NotificationType.COMMUNITY_REPLIES,
                status=NotificationDeliveryStatus.SKIPPED,
                scheduled_at_utc=now_aware,
                dispatched_at_utc=now_aware,
                dedupe_key=None,
                payload=event_payload,
                reason=reason,
            )
            await session.commit()
            return {"notified": False, "reason": reason}

    window_start_naive = (now_aware - dt.timedelta(seconds=REPLY_WINDOW_SECONDS)).replace(tzinfo=None)
    recent_sent_count = int(
        (
            await session.scalar(
                select(func.count(NotificationDispatchLog.id)).where(
                    NotificationDispatchLog.user_id == target_uuid,
                    NotificationDispatchLog.type == NotificationType.COMMUNITY_REPLIES,
                    NotificationDispatchLog.status == NotificationDeliveryStatus.SENT,
                    NotificationDispatchLog.dispatched_at_utc >= window_start_naive,
                )
            )
        )
        or 0
    )
    if recent_sent_count >= MAX_REPLIES_PER_HOUR:
        reason = "Hourly notification limit reached for target user"
        await _atomic_insert_sent_or_log(
            session,
            user_uuid=target_uuid,
            notif_type=NotificationType.COMMUNITY_REPLIES,
            status=NotificationDeliveryStatus.SKIPPED,
            scheduled_at_utc=now_aware,
            dispatched_at_utc=now_aware,
            dedupe_key=None,
            payload=event_payload,
            reason=reason,
        )
        await session.commit()
        return {"notified": False, "reason": reason}

    scheduler = NotificationSchedulerService(dispatcher=dispatcher)
    job = scheduler.build_community_reply_job(
        user_id=str(target_uuid),
        reply_count=reply_count,
        latest_reply_at_utc=occurred_at_utc,
        timezone=settings_row.timezone,
        now_utc=now_aware,
    )
    dispatch = (await scheduler.dispatch_jobs([job]))[0]
    ms = int(now_aware.timestamp() * 1000)
    per_event_key = f"{job.job_id}:{actor_id}:{ms}:{secrets.token_hex(4)}"
    await _atomic_insert_sent_or_log(
        session,
        user_uuid=target_uuid,
        notif_type=NotificationType.COMMUNITY_REPLIES,
        status=NotificationDeliveryStatus.SENT if dispatch.delivered else NotificationDeliveryStatus.FAILED,
        scheduled_at_utc=dt.datetime.fromisoformat(job.scheduled_at_utc),
        dispatched_at_utc=dt.datetime.fromisoformat(dispatch.dispatched_at_utc),
        dedupe_key=per_event_key if dispatch.delivered else None,
        payload=event_payload,
        reason=None if dispatch.delivered else dispatch.message,
    )
    await session.commit()
    return {
        "notified": dispatch.delivered,
        "job": job.to_dict(),
        "dispatch": dispatch.to_dict(),
    }


async def list_user_notifications(
    session: AsyncSession,
    *,
    user_id: str,
) -> NotificationsInboxResponse:
    """Return latest 30 NotificationDispatchLog entries for the caller (GET /api/notifications)."""
    user_uuid = uuid.UUID(user_id)
    rows = list(
        (
            await session.scalars(
                select(NotificationDispatchLog)
                .where(NotificationDispatchLog.user_id == user_uuid)
                .order_by(desc(NotificationDispatchLog.dispatched_at_utc))
                .limit(30)
            )
        ).all()
    )
    items = [
        NotificationDispatchLogItemSchema(
            id=row.id,
            user_id=row.user_id,
            type=row.type,
            status=row.status,
            channel=row.channel,
            scheduled_at_utc=row.scheduled_at_utc,
            dispatched_at_utc=row.dispatched_at_utc,
            dedupe_key=row.dedupe_key,
            payload=row.payload,
            reason=row.reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]
    return NotificationsInboxResponse(total=len(items), notifications=items)
