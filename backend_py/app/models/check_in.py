from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Boolean, Date, ForeignKey, Index, Integer, String, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import DailyParticipationStatus, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


class DailyWellnessCheckIn(Base):
    __tablename__ = "DailyWellnessCheckIn"
    __table_args__ = (
        Index("DailyWellnessCheckIn_userId_entryDate_key", "userId", "entryDate", unique=True),
        Index("DailyWellnessCheckIn_userId_entryDate_idx", "userId", "entryDate"),
        Index("DailyWellnessCheckIn_userId_checkInDate_key", "userId", "checkInDate", unique=True),
        Index("DailyWellnessCheckIn_userId_checkInDate_idx", "userId", "checkInDate"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    check_in_date: Mapped[date] = mapped_column("checkInDate", Date, nullable=False)
    entry_date: Mapped[date] = mapped_column("entryDate", Date, nullable=False)
    mood: Mapped[str] = mapped_column("mood", Text, nullable=False)
    habits: Mapped[dict[str, Any] | list[Any]] = mapped_column(
        "habits",
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    water_intake_ml: Mapped[int] = mapped_column(
        "waterIntakeMl",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    physical_activity: Mapped[bool] = mapped_column(
        "physicalActivity",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    healthy_eating: Mapped[bool] = mapped_column(
        "healthyEating",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    sleep_quality: Mapped[bool] = mapped_column(
        "sleepQuality",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    mindfulness: Mapped[bool] = mapped_column(
        "mindfulness",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    consistency: Mapped[DailyParticipationStatus] = mapped_column(
        "consistency",
        pg_enum(DailyParticipationStatus, "DailyParticipationStatus"),
        nullable=False,
    )
    reflection: Mapped[str | None] = mapped_column("reflection", String(500), nullable=True)
    reflection_prompt: Mapped[str | None] = mapped_column("reflectionPrompt", Text, nullable=True)
    reflection_text: Mapped[str | None] = mapped_column("reflectionText", Text, nullable=True)
    encouragement: Mapped[str | None] = mapped_column("encouragement", Text, nullable=True)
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

    user: Mapped[User] = relationship(back_populates="daily_wellness_check_ins")
