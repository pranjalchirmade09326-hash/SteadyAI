from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import NotificationDeliveryStatus, NotificationType, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


class UserNotificationSettings(Base):
    __tablename__ = "UserNotificationSettings"
    __table_args__ = (
        Index("UserNotificationSettings_userId_key", "userId", unique=True),
        Index("UserNotificationSettings_timezone_idx", "timezone"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    daily_check_in_reminder: Mapped[bool] = mapped_column(
        "dailyCheckInReminder",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    weekly_reflection: Mapped[bool] = mapped_column(
        "weeklyReflection",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    community_replies: Mapped[bool] = mapped_column(
        "communityReplies",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    email_notifications: Mapped[bool] = mapped_column(
        "emailNotifications",
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    push_notifications: Mapped[bool] = mapped_column(
        "pushNotifications",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    challenge_updates: Mapped[bool] = mapped_column(
        "challengeUpdates",
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    ai_recommendations: Mapped[bool] = mapped_column(
        "aiRecommendations",
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    timezone: Mapped[str] = mapped_column(
        "timezone",
        Text,
        nullable=False,
        default="UTC",
        server_default=text("'UTC'::text"),
    )
    daily_reminder_hour_local: Mapped[int] = mapped_column(
        "dailyReminderHourLocal",
        Integer,
        nullable=False,
        default=9,
        server_default=text("9"),
    )
    weekly_reflection_day_local: Mapped[int] = mapped_column(
        "weeklyReflectionDayLocal",
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    weekly_reflection_hour_local: Mapped[int] = mapped_column(
        "weeklyReflectionHourLocal",
        Integer,
        nullable=False,
        default=18,
        server_default=text("18"),
    )
    community_reply_cooldown_minutes: Mapped[int] = mapped_column(
        "communityReplyCooldownMinutes",
        Integer,
        nullable=False,
        default=30,
        server_default=text("30"),
    )
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="notification_settings")


class NotificationDispatchLog(Base):
    __tablename__ = "NotificationDispatchLog"
    __table_args__ = (
        Index("NotificationDispatchLog_userId_type_dispatchedAtUtc_idx", "userId", "type", "dispatchedAtUtc"),
        Index("NotificationDispatchLog_dedupeKey_key", "dedupeKey", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    type: Mapped[NotificationType] = mapped_column("type", pg_enum(NotificationType, "NotificationType"), nullable=False)
    status: Mapped[NotificationDeliveryStatus] = mapped_column(
        "status",
        pg_enum(NotificationDeliveryStatus, "NotificationDeliveryStatus"),
        nullable=False,
        default=NotificationDeliveryStatus.SENT,
        server_default=text("'SENT'::\"NotificationDeliveryStatus\""),
    )
    channel: Mapped[str] = mapped_column(
        "channel",
        Text,
        nullable=False,
        default="IN_APP",
        server_default=text("'IN_APP'::text"),
    )
    scheduled_at_utc: Mapped[datetime] = mapped_column("scheduledAtUtc", UtcNaive(), nullable=False)
    dispatched_at_utc: Mapped[datetime] = mapped_column(
        "dispatchedAtUtc",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    dedupe_key: Mapped[str | None] = mapped_column("dedupeKey", Text, nullable=True)
    payload: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("payload", JSONB, nullable=True)
    reason: Mapped[str | None] = mapped_column("reason", Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        "updatedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        onupdate=utcnow,
    )

    user: Mapped[User] = relationship(back_populates="notification_dispatch_logs")
