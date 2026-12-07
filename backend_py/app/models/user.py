from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow
from app.models.enums import CoachAssignmentStatus, UserRole, pg_enum
from app.models.types import UtcNaive


def _uuid_str() -> str:
    return str(uuid.uuid4())


class User(Base):
    __tablename__ = "User"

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


class WorkspaceMember(Base):
    __tablename__ = "WorkspaceMember"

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


class CoachAssignment(Base):
    __tablename__ = "CoachAssignment"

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


class UserApiKeys(Base):
    __tablename__ = "UserApiKeys"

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
