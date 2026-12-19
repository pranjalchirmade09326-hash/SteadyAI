from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Index, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import AgentEventType, AgentRunStatus, AssistantMessageRole, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


def _uuid_str() -> str:
    return str(uuid.uuid4())


class AgentDefinition(Base):
    __tablename__ = "AgentDefinition"
    __table_args__ = (Index("AgentDefinition_agentId_key", "agentId", unique=True),)

    id: Mapped[str] = mapped_column("id", Text, primary_key=True, default=_uuid_str)
    agent_id: Mapped[str] = mapped_column("agentId", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("description", Text, nullable=True)
    version: Mapped[str] = mapped_column(
        "version",
        Text,
        nullable=False,
        default="1.0.0",
        server_default=text("'1.0.0'::text"),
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

    runs: Mapped[list[AgentRun]] = relationship(back_populates="agent_definition")


class AgentRun(Base):
    __tablename__ = "AgentRun"
    __table_args__ = (
        Index("AgentRun_userId_startedAt_idx", "userId", "startedAt"),
        Index("AgentRun_agentDefinitionId_startedAt_idx", "agentDefinitionId", "startedAt"),
    )

    id: Mapped[str] = mapped_column("id", Text, primary_key=True, default=_uuid_str)
    agent_definition_id: Mapped[str] = mapped_column(
        "agentDefinitionId",
        Text,
        ForeignKey("AgentDefinition.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
    )
    status: Mapped[AgentRunStatus] = mapped_column(
        "status",
        pg_enum(AgentRunStatus, "AgentRunStatus"),
        nullable=False,
        default=AgentRunStatus.RUNNING,
        server_default=text("'RUNNING'::\"AgentRunStatus\""),
    )
    input: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("input", JSONB, nullable=True)
    output: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("output", JSONB, nullable=True)
    error: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("error", JSONB, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        "startedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    ended_at: Mapped[datetime | None] = mapped_column("endedAt", UtcNaive(), nullable=True)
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

    agent_definition: Mapped[AgentDefinition] = relationship(back_populates="runs")
    user: Mapped[User] = relationship(back_populates="agent_runs")
    events: Mapped[list[AgentEvent]] = relationship(back_populates="run", passive_deletes=True)


class AgentEvent(Base):
    __tablename__ = "AgentEvent"
    __table_args__ = (Index("AgentEvent_runId_createdAt_idx", "runId", "createdAt"),)

    id: Mapped[str] = mapped_column("id", Text, primary_key=True, default=_uuid_str)
    run_id: Mapped[str] = mapped_column(
        "runId",
        Text,
        ForeignKey("AgentRun.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    type: Mapped[AgentEventType] = mapped_column("type", pg_enum(AgentEventType, "AgentEventType"), nullable=False)
    payload: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("payload", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    run: Mapped[AgentRun] = relationship(back_populates="events")


class AssistantConversation(Base):
    __tablename__ = "AssistantConversation"
    __table_args__ = (Index("AssistantConversation_userId_updatedAt_idx", "userId", "updatedAt"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        "title",
        Text,
        nullable=False,
        default="New wellness chat",
        server_default=text("'New wellness chat'::text"),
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

    user: Mapped[User] = relationship(back_populates="assistant_conversations")
    messages: Mapped[list[AssistantMessage]] = relationship(back_populates="conversation", passive_deletes=True)


class AssistantMessage(Base):
    __tablename__ = "AssistantMessage"
    __table_args__ = (Index("AssistantMessage_conversationId_createdAt_idx", "conversationId", "createdAt"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        "conversationId",
        Uuid(as_uuid=True),
        ForeignKey("AssistantConversation.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    role: Mapped[AssistantMessageRole] = mapped_column(
        "role",
        pg_enum(AssistantMessageRole, "AssistantMessageRole"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column("content", Text, nullable=False)
    routed_to: Mapped[str | None] = mapped_column("routedTo", Text, nullable=True)
    intent: Mapped[str | None] = mapped_column("intent", Text, nullable=True)
    metadata_: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("metadata", JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    conversation: Mapped[AssistantConversation] = relationship(back_populates="messages")
