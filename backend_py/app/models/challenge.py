from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow
from app.models.enums import ChallengeStatus, DailyParticipationStatus, ParticipationStatus, pg_enum
from app.models.types import UtcNaive


class CommunityGroup(Base):
    __tablename__ = "CommunityGroup"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column("name", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("description", Text, nullable=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        "ownerId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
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


class Challenge(Base):
    __tablename__ = "Challenge"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    group_id: Mapped[uuid.UUID] = mapped_column(
        "groupId",
        Uuid(as_uuid=True),
        ForeignKey("CommunityGroup.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    creator_id: Mapped[uuid.UUID] = mapped_column(
        "creatorId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column("title", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("description", Text, nullable=True)
    daily_task_description: Mapped[str | None] = mapped_column("dailyTaskDescription", Text, nullable=True)
    starts_at: Mapped[datetime | None] = mapped_column("startsAt", UtcNaive(), nullable=True)
    ends_at: Mapped[datetime | None] = mapped_column("endsAt", UtcNaive(), nullable=True)
    status: Mapped[ChallengeStatus] = mapped_column(
        "status",
        pg_enum(ChallengeStatus, "ChallengeStatus"),
        nullable=False,
        default=ChallengeStatus.DRAFT,
        server_default=text("'DRAFT'::\"ChallengeStatus\""),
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


class ChallengeParticipation(Base):
    __tablename__ = "ChallengeParticipation"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    challenge_id: Mapped[uuid.UUID] = mapped_column(
        "challengeId",
        Uuid(as_uuid=True),
        ForeignKey("Challenge.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    status: Mapped[ParticipationStatus] = mapped_column(
        "status",
        pg_enum(ParticipationStatus, "ParticipationStatus"),
        nullable=False,
        default=ParticipationStatus.JOINED,
        server_default=text("'JOINED'::\"ParticipationStatus\""),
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


class ChallengeCheckIn(Base):
    __tablename__ = "ChallengeCheckIn"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    challenge_id: Mapped[uuid.UUID] = mapped_column(
        "challengeId",
        Uuid(as_uuid=True),
        ForeignKey("Challenge.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    participation_id: Mapped[uuid.UUID] = mapped_column(
        "participationId",
        Uuid(as_uuid=True),
        ForeignKey("ChallengeParticipation.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    check_in_date: Mapped[datetime] = mapped_column("checkInDate", UtcNaive(), nullable=False)
    participation_status: Mapped[DailyParticipationStatus] = mapped_column(
        "participationStatus",
        pg_enum(DailyParticipationStatus, "DailyParticipationStatus"),
        nullable=False,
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
