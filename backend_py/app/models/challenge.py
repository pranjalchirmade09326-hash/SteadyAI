from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import ChallengeStatus, DailyParticipationStatus, ParticipationStatus, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.community import Post
    from app.models.user import User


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

    owner: Mapped[User] = relationship(back_populates="owned_groups")
    challenges: Mapped[list[Challenge]] = relationship(back_populates="group", passive_deletes=True)
    posts: Mapped[list[Post]] = relationship(back_populates="group", passive_deletes=True)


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
    category: Mapped[str] = mapped_column(
        "category",
        Text,
        nullable=False,
        default="Daily Consistency",
        server_default=text("'Daily Consistency'::text"),
    )
    difficulty: Mapped[str] = mapped_column(
        "difficulty",
        Text,
        nullable=False,
        default="Beginner",
        server_default=text("'Beginner'::text"),
    )
    duration_days: Mapped[int] = mapped_column(
        "durationDays",
        Integer,
        nullable=False,
        default=30,
        server_default=text("30"),
    )
    reward: Mapped[str | None] = mapped_column("reward", Text, nullable=True)
    daily_tasks: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("dailyTasks", JSONB, nullable=True)
    reward_badge: Mapped[str | None] = mapped_column("rewardBadge", Text, nullable=True)
    reward_points: Mapped[int] = mapped_column(
        "rewardPoints",
        Integer,
        nullable=False,
        default=150,
        server_default=text("150"),
    )
    image_url: Mapped[str | None] = mapped_column("imageUrl", Text, nullable=True)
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

    group: Mapped[CommunityGroup] = relationship(back_populates="challenges")
    creator: Mapped[User] = relationship(back_populates="challenges")
    participations: Mapped[list[ChallengeParticipation]] = relationship(
        back_populates="challenge",
        passive_deletes=True,
    )
    check_ins: Mapped[list[ChallengeCheckIn]] = relationship(back_populates="challenge", passive_deletes=True)
    posts: Mapped[list[Post]] = relationship(back_populates="challenge", passive_deletes=True)


class ChallengeParticipation(Base):
    __tablename__ = "ChallengeParticipation"
    __table_args__ = (
        Index("ChallengeParticipation_userId_idx", "userId"),
        Index("ChallengeParticipation_challengeId_userId_key", "challengeId", "userId", unique=True),
    )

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

    challenge: Mapped[Challenge] = relationship(back_populates="participations")
    user: Mapped[User] = relationship(back_populates="participations")
    check_ins: Mapped[list[ChallengeCheckIn]] = relationship(back_populates="participation", passive_deletes=True)


class ChallengeCheckIn(Base):
    __tablename__ = "ChallengeCheckIn"
    __table_args__ = (
        Index("ChallengeCheckIn_challengeId_checkInDate_idx", "challengeId", "checkInDate"),
        Index("ChallengeCheckIn_participationId_checkInDate_key", "participationId", "checkInDate", unique=True),
    )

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
    completed_task_ids: Mapped[list[str]] = mapped_column(
        "completedTaskIds",
        ARRAY(Text),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::text[]"),
    )
    note: Mapped[str | None] = mapped_column("note", Text, nullable=True)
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

    challenge: Mapped[Challenge] = relationship(back_populates="check_ins")
    participation: Mapped[ChallengeParticipation] = relationship(back_populates="check_ins")
