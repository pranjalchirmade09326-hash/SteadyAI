from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from sqlalchemy import ForeignKey, Index, Integer, Numeric, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import (
    HealthConnectionStatus,
    HealthProvider,
    HealthRecordType,
    SyncBatchStatus,
    pg_enum,
)
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


class UserHealthConnection(Base):
    __tablename__ = "UserHealthConnection"
    __table_args__ = (
        Index("UserHealthConnection_userId_provider_idx", "userId", "provider"),
        Index(
            "UserHealthConnection_userId_provider_deviceInstallId_key",
            "userId",
            "provider",
            "deviceInstallId",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    provider: Mapped[HealthProvider] = mapped_column(
        "provider",
        pg_enum(HealthProvider, "HealthProvider"),
        nullable=False,
        default=HealthProvider.HEALTH_CONNECT,
        server_default=text("'HEALTH_CONNECT'::\"HealthProvider\""),
    )
    status: Mapped[HealthConnectionStatus] = mapped_column(
        "status",
        pg_enum(HealthConnectionStatus, "HealthConnectionStatus"),
        nullable=False,
        default=HealthConnectionStatus.ACTIVE,
        server_default=text("'ACTIVE'::\"HealthConnectionStatus\""),
    )
    granted_scopes: Mapped[list[str] | None] = mapped_column("grantedScopes", ARRAY(Text), nullable=True)
    device_install_id: Mapped[str] = mapped_column("deviceInstallId", Text, nullable=False)
    last_synced_at: Mapped[datetime | None] = mapped_column("lastSyncedAt", UtcNaive(), nullable=True)
    last_cursor: Mapped[str | None] = mapped_column("lastCursor", Text, nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column("revokedAt", UtcNaive(), nullable=True)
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

    user: Mapped[User] = relationship(back_populates="health_connections")
    sync_batches: Mapped[list[HealthSyncBatch]] = relationship(back_populates="connection", passive_deletes=True)
    records: Mapped[list[HealthRecord]] = relationship(back_populates="connection", passive_deletes=True)


class HealthSyncBatch(Base):
    __tablename__ = "HealthSyncBatch"
    __table_args__ = (Index("HealthSyncBatch_connectionId_startedAt_idx", "connectionId", "startedAt"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    connection_id: Mapped[uuid.UUID] = mapped_column(
        "connectionId",
        Uuid(as_uuid=True),
        ForeignKey("UserHealthConnection.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    started_at: Mapped[datetime] = mapped_column(
        "startedAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )
    completed_at: Mapped[datetime | None] = mapped_column("completedAt", UtcNaive(), nullable=True)
    status: Mapped[SyncBatchStatus] = mapped_column(
        "status",
        pg_enum(SyncBatchStatus, "SyncBatchStatus"),
        nullable=False,
        default=SyncBatchStatus.STARTED,
        server_default=text("'STARTED'::\"SyncBatchStatus\""),
    )
    records_received: Mapped[int] = mapped_column(
        "recordsReceived",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    error_message: Mapped[str | None] = mapped_column("errorMessage", Text, nullable=True)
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

    connection: Mapped[UserHealthConnection] = relationship(back_populates="sync_batches")
    records: Mapped[list[HealthRecord]] = relationship(back_populates="sync_batch", passive_deletes=True)


class HealthRecord(Base):
    __tablename__ = "HealthRecord"
    __table_args__ = (
        Index("HealthRecord_userId_type_startTime_idx", "userId", "type", "startTime"),
        Index(
            "HealthRecord_connectionId_externalRecordId_type_key",
            "connectionId",
            "externalRecordId",
            "type",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        "connectionId",
        Uuid(as_uuid=True),
        ForeignKey("UserHealthConnection.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    sync_batch_id: Mapped[uuid.UUID | None] = mapped_column(
        "syncBatchId",
        Uuid(as_uuid=True),
        ForeignKey("HealthSyncBatch.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    external_record_id: Mapped[str] = mapped_column("externalRecordId", Text, nullable=False)
    type: Mapped[HealthRecordType] = mapped_column("type", pg_enum(HealthRecordType, "HealthRecordType"), nullable=False)
    start_time: Mapped[datetime] = mapped_column("startTime", UtcNaive(), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column("endTime", UtcNaive(), nullable=True)
    value: Mapped[Decimal | None] = mapped_column("value", Numeric(12, 4), nullable=True)
    unit: Mapped[str | None] = mapped_column("unit", Text, nullable=True)
    source_app: Mapped[str | None] = mapped_column("sourceApp", Text, nullable=True)
    metadata_json: Mapped[dict[str, Any] | list[Any] | None] = mapped_column("metadata", JSONB, nullable=True)
    source_updated_at: Mapped[datetime | None] = mapped_column("sourceUpdatedAt", UtcNaive(), nullable=True)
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

    user: Mapped[User] = relationship(back_populates="health_records")
    connection: Mapped[UserHealthConnection] = relationship(back_populates="records")
    sync_batch: Mapped[HealthSyncBatch | None] = relationship(back_populates="records")
