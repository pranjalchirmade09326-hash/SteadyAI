from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from app.core import timeutil
from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)

# Names of real external notification transports (SMTP/push/SMS) safe to mark rows SENT in production.
REAL_PRODUCTION_DISPATCHERS: frozenset[str] = frozenset()
UNCONFIGURED_PRODUCTION_MESSAGE = "No real notification sender is configured in production"

SchedulerNotificationType = Literal[
    "DAILY_CHECK_IN_REMINDER",
    "WEEKLY_REFLECTION",
    "COMMUNITY_REPLIES",
]


@dataclass(frozen=True, slots=True)
class NotificationJobData:
    """Internal notification job envelope matching Node NotificationJob."""

    job_id: str
    user_id: str
    type: SchedulerNotificationType
    scheduled_at_utc: str
    timezone: str
    payload: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "jobId": self.job_id,
            "userId": self.user_id,
            "type": self.type,
            "scheduledAtUtc": self.scheduled_at_utc,
            "timezone": self.timezone,
            "payload": self.payload,
        }


@dataclass(frozen=True, slots=True)
class NotificationDispatchResultData:
    """Delivery outcome returned by a NotificationDispatcher adapter."""

    job_id: str
    user_id: str
    type: SchedulerNotificationType
    dispatched_at_utc: str
    delivered: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "jobId": self.job_id,
            "userId": self.user_id,
            "type": self.type,
            "dispatchedAtUtc": self.dispatched_at_utc,
            "delivered": self.delivered,
            "message": self.message,
        }


def build_supportive_message(notification_type: SchedulerNotificationType) -> str:
    """Return supportive notification copy verbatim from Node buildSupportiveMessage."""
    if notification_type == "DAILY_CHECK_IN_REMINDER":
        return "Small progress counts. When you are ready, take a minute for today's check-in."
    if notification_type == "WEEKLY_REFLECTION":
        return "Your weekly reflection is ready. Use it as a light guide for your next steps."
    return "You have new community replies. Check in when it fits your schedule."


def _iso_ms_z(value_dt: Any) -> str:
    return value_dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")  # type: ignore[no-any-return]


class NotificationDispatcher(Protocol):
    """Pluggable async delivery adapter interface (Plan 7.3 & Q8)."""

    async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData: ...


def is_real_notification_sender_configured(settings: Settings | None = None) -> bool:
    """Return True only when a real external notification sender is configured."""
    active = settings if settings is not None else get_settings()
    return active.notification_dispatcher in REAL_PRODUCTION_DISPATCHERS


class ConsoleNotificationDispatcher:
    """Default Q8 console logger dispatcher without external push/email side effects."""

    def __init__(self, *, app_env: str | None = None) -> None:
        self._app_env = app_env

    async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData:
        eff_env = self._app_env if self._app_env is not None else get_settings().app_env
        if eff_env == "production":
            logger.warning(
                "Skipping notification delivery in production (no real sender) channel=CONSOLE type=%s userId=%s",
                job.type,
                job.user_id,
            )
            return NotificationDispatchResultData(
                job_id=job.job_id,
                user_id=job.user_id,
                type=job.type,
                dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
                delivered=False,
                message=UNCONFIGURED_PRODUCTION_MESSAGE,
            )
        message = build_supportive_message(job.type)
        logger.info(
            "Notification dispatched channel=CONSOLE type=%s userId=%s jobId=%s timezone=%s",
            job.type,
            job.user_id,
            job.job_id,
            job.timezone,
        )
        return NotificationDispatchResultData(
            job_id=job.job_id,
            user_id=job.user_id,
            type=job.type,
            dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
            delivered=True,
            message=message,
        )


class InAppNotificationDispatcher:
    """Silent in-app dispatcher backed purely by NotificationDispatchLog persistence."""

    def __init__(self, *, app_env: str | None = None) -> None:
        self._app_env = app_env

    async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData:
        eff_env = self._app_env if self._app_env is not None else get_settings().app_env
        if eff_env == "production":
            logger.warning(
                "Skipping notification delivery in production (no real sender) channel=IN_APP type=%s userId=%s",
                job.type,
                job.user_id,
            )
            return NotificationDispatchResultData(
                job_id=job.job_id,
                user_id=job.user_id,
                type=job.type,
                dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
                delivered=False,
                message=UNCONFIGURED_PRODUCTION_MESSAGE,
            )
        return NotificationDispatchResultData(
            job_id=job.job_id,
            user_id=job.user_id,
            type=job.type,
            dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
            delivered=True,
            message=build_supportive_message(job.type),
        )


class NoopNotificationDispatcher:
    """Disabled dispatcher used when NOTIFICATION_DISPATCHER=none (never delivers or marks SENT)."""

    async def dispatch(self, job: NotificationJobData) -> NotificationDispatchResultData:
        return NotificationDispatchResultData(
            job_id=job.job_id,
            user_id=job.user_id,
            type=job.type,
            dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
            delivered=False,
            message="Notification dispatcher is disabled",
        )


def build_default_dispatcher(settings: Settings | None = None) -> NotificationDispatcher:
    """Select the configured notification dispatcher without marking unconfigured prod deliveries SENT."""
    active = settings if settings is not None else get_settings()
    if active.notification_dispatcher == "none":
        return NoopNotificationDispatcher()
    if active.notification_dispatcher == "in_app":
        return InAppNotificationDispatcher(app_env=active.app_env)
    return ConsoleNotificationDispatcher(app_env=active.app_env)


async def safe_dispatch(
    dispatcher: NotificationDispatcher,
    job: NotificationJobData,
) -> NotificationDispatchResultData:
    """Execute dispatcher safely, converting transport failures into delivered=False."""
    try:
        return await dispatcher.dispatch(job)
    except Exception as exc:  # noqa: BLE001 — isolate per-user delivery adapter failures
        logger.warning(
            "Notification delivery failed type=%s userId=%s errType=%s",
            job.type,
            job.user_id,
            type(exc).__name__,
        )
        return NotificationDispatchResultData(
            job_id=job.job_id,
            user_id=job.user_id,
            type=job.type,
            dispatched_at_utc=_iso_ms_z(timeutil.utc_now()),
            delivered=False,
            message=f"Delivery error: {type(exc).__name__}",
        )
