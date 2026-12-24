from __future__ import annotations

import uuid
from typing import Any, Literal

from app.models.enums import NotificationDeliveryStatus, NotificationType
from app.schemas.common import CamelModel, JsDatetime

SchedulerNotificationType = Literal[
    "DAILY_CHECK_IN_REMINDER",
    "WEEKLY_REFLECTION",
    "COMMUNITY_REPLIES",
]


class NotificationJobSchema(CamelModel):
    job_id: str
    user_id: str
    type: SchedulerNotificationType
    scheduled_at_utc: str
    timezone: str
    payload: dict[str, Any]


class NotificationDispatchResultSchema(CamelModel):
    job_id: str
    user_id: str
    type: SchedulerNotificationType
    dispatched_at_utc: str
    delivered: bool
    message: str


class NotificationDispatchLogItemSchema(CamelModel):
    id: uuid.UUID
    user_id: uuid.UUID
    type: NotificationType
    status: NotificationDeliveryStatus
    channel: str
    scheduled_at_utc: JsDatetime
    dispatched_at_utc: JsDatetime
    dedupe_key: str | None
    payload: dict[str, Any] | list[Any] | None
    reason: str | None
    created_at: JsDatetime
    updated_at: JsDatetime


class NotificationsInboxResponse(CamelModel):
    total: int
    notifications: list[NotificationDispatchLogItemSchema]
