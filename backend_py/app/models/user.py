from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Index, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import CoachAssignmentStatus, UserRole, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.agent import AgentRun
    from app.models.challenge import Challenge, ChallengeParticipation, CommunityGroup
    from app.models.community import Post, Reaction
    from app.models.health import HealthRecord, UserHealthConnection
    from app.models.notification import NotificationDispatchLog, UserNotificationSettings
    from app.models.nutrition import (
        NutritionDailySummary,
        NutritionEntry,
        NutritionHealthCorrelation,
        UserNutritionGoal,
        WaterIntakeLog,
    )
    from app.models.store import CoachFeedbackRequest, Product, Purchase


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "User"
    __table_args__ = (
        Index("User_email_key", "email", unique=True),
        Index("User_username_key", "username", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column("email", Text, nullable=False)
    username: Mapped[str] = mapped_column("username", Text, nullable=False)
    display_name: Mapped[str | None] = mapped_column("displayName", Text, nullable=True)
    primary_goal: Mapped[str | None] = mapped_column("primaryGoal", Text, nullable=True)
    experience_level: Mapped[str | None] = mapped_column("experienceLevel", Text, nullable=True)
    dietary_preferences: Mapped[list[str] | None] = mapped_column(
        "dietaryPreferences",
        ARRAY(Text),
        nullable=True,
        default=list,
        server_default=text("ARRAY[]::TEXT[]"),
    )
    time_availability: Mapped[str | None] = mapped_column("timeAvailability", Text, nullable=True)
    onboarding_completed: Mapped[bool] = mapped_column(
        "onboardingCompleted",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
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
    password_hash: Mapped[str | None] = mapped_column("passwordHash", Text, nullable=True)
    role: Mapped[UserRole] = mapped_column(
        "role",
        pg_enum(UserRole, "UserRole"),
        nullable=False,
        default=UserRole.MEMBER,
        server_default=text("'MEMBER'::\"UserRole\""),
    )

    owned_workspaces: Mapped[list[Workspace]] = relationship(back_populates="owner")
    workspace_memberships: Mapped[list[WorkspaceMember]] = relationship(back_populates="user", passive_deletes=True)
    coach_assignments: Mapped[list[CoachAssignment]] = relationship(
        foreign_keys="CoachAssignment.coach_id",
        back_populates="coach",
        passive_deletes=True,
    )
    member_assignments: Mapped[list[CoachAssignment]] = relationship(
        foreign_keys="CoachAssignment.member_id",
        back_populates="member",
        passive_deletes=True,
    )
    owned_groups: Mapped[list[CommunityGroup]] = relationship(back_populates="owner", passive_deletes=True)
    challenges: Mapped[list[Challenge]] = relationship(back_populates="creator", passive_deletes=True)
    participations: Mapped[list[ChallengeParticipation]] = relationship(back_populates="user", passive_deletes=True)
    posts: Mapped[list[Post]] = relationship(back_populates="author", passive_deletes=True)
    reactions: Mapped[list[Reaction]] = relationship(back_populates="user", passive_deletes=True)
    products: Mapped[list[Product]] = relationship(back_populates="creator", passive_deletes=True)
    purchases: Mapped[list[Purchase]] = relationship(back_populates="buyer", passive_deletes=True)
    coach_feedback_requests: Mapped[list[CoachFeedbackRequest]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    notification_settings: Mapped[UserNotificationSettings | None] = relationship(
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )
    notification_dispatch_logs: Mapped[list[NotificationDispatchLog]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    health_connections: Mapped[list[UserHealthConnection]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    health_records: Mapped[list[HealthRecord]] = relationship(back_populates="user", passive_deletes=True)
    nutrition_entries: Mapped[list[NutritionEntry]] = relationship(back_populates="user", passive_deletes=True)
    nutrition_goal: Mapped[UserNutritionGoal | None] = relationship(
        back_populates="user",
        uselist=False,
        passive_deletes=True,
    )
    water_intake_logs: Mapped[list[WaterIntakeLog]] = relationship(back_populates="user", passive_deletes=True)
    api_keys: Mapped[UserApiKeys | None] = relationship(back_populates="user", uselist=False, passive_deletes=True)
    nutrition_daily_summaries: Mapped[list[NutritionDailySummary]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    nutrition_health_correlations: Mapped[list[NutritionHealthCorrelation]] = relationship(
        back_populates="user",
        passive_deletes=True,
    )
    agent_runs: Mapped[list[AgentRun]] = relationship(back_populates="user")


class Workspace(Base):
    __tablename__ = "Workspace"

    id: Mapped[str] = mapped_column("id", Text, primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column("name", Text, nullable=False)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        "ownerId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="RESTRICT", onupdate="CASCADE"),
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

    owner: Mapped[User] = relationship(back_populates="owned_workspaces")
    members: Mapped[list[WorkspaceMember]] = relationship(back_populates="workspace", passive_deletes=True)
    coach_assignments: Mapped[list[CoachAssignment]] = relationship(back_populates="workspace", passive_deletes=True)


class WorkspaceMember(Base):
    __tablename__ = "WorkspaceMember"
    __table_args__ = (Index("WorkspaceMember_workspaceId_userId_key", "workspaceId", "userId", unique=True),)

    id: Mapped[str] = mapped_column("id", Text, primary_key=True, default=_uuid_str)
    workspace_id: Mapped[str] = mapped_column(
        "workspaceId",
        Text,
        ForeignKey("Workspace.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    role: Mapped[UserRole] = mapped_column("role", pg_enum(UserRole, "UserRole"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    workspace: Mapped[Workspace] = relationship(back_populates="members")
    user: Mapped[User] = relationship(back_populates="workspace_memberships")


class CoachAssignment(Base):
    __tablename__ = "CoachAssignment"
    __table_args__ = (
        Index("CoachAssignment_coachId_status_idx", "coachId", "status"),
        Index("CoachAssignment_memberId_status_idx", "memberId", "status"),
        Index("CoachAssignment_workspaceId_idx", "workspaceId"),
        Index("CoachAssignment_coachId_memberId_key", "coachId", "memberId", unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    coach_id: Mapped[uuid.UUID] = mapped_column(
        "coachId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        "memberId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[str | None] = mapped_column(
        "workspaceId",
        Text,
        ForeignKey("Workspace.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    status: Mapped[CoachAssignmentStatus] = mapped_column(
        "status",
        pg_enum(CoachAssignmentStatus, "CoachAssignmentStatus"),
        nullable=False,
        default=CoachAssignmentStatus.ACTIVE,
        server_default=text("'ACTIVE'::\"CoachAssignmentStatus\""),
    )
    assigned_at: Mapped[datetime] = mapped_column(
        "assignedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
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

    coach: Mapped[User] = relationship(foreign_keys=[coach_id], back_populates="coach_assignments")
    member: Mapped[User] = relationship(foreign_keys=[member_id], back_populates="member_assignments")
    workspace: Mapped[Workspace | None] = relationship(back_populates="coach_assignments")


class UserApiKeys(Base):
    __tablename__ = "UserApiKeys"
    __table_args__ = (Index("UserApiKeys_userId_key", "userId", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    gemini_api_key: Mapped[str | None] = mapped_column("geminiApiKey", Text, nullable=True)
    groq_api_key: Mapped[str | None] = mapped_column("groqApiKey", Text, nullable=True)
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

    user: Mapped[User] = relationship(back_populates="api_keys")
