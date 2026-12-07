from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow
from app.models.enums import AgentEventType, AgentRunStatus, pg_enum
from app.models.types import UtcNaive


def _uuid_str() -> str:
    return str(uuid.uuid4())


class AgentDefinition(Base):
    __tablename__ = "AgentDefinition"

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


class AgentRun(Base):
    __tablename__ = "AgentRun"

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


class AgentEvent(Base):
    __tablename__ = "AgentEvent"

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
