from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Index, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow
from app.models.enums import ExerciseMediaType, pg_enum
from app.models.types import UtcNaive


class ExerciseMedia(Base):
    __tablename__ = "ExerciseMedia"
    __table_args__ = (Index("ExerciseMedia_normalizedName_key", "normalizedName", unique=True),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    normalized_name: Mapped[str] = mapped_column("normalizedName", Text, nullable=False)
    display_name: Mapped[str] = mapped_column("displayName", Text, nullable=False)
    thumbnail_label: Mapped[str | None] = mapped_column("thumbnailLabel", Text, nullable=True)
    media_url: Mapped[str | None] = mapped_column("mediaUrl", Text, nullable=True)
    media_type: Mapped[ExerciseMediaType] = mapped_column(
        "mediaType",
        pg_enum(ExerciseMediaType, "ExerciseMediaType"),
        nullable=False,
        default=ExerciseMediaType.NONE,
        server_default=text("'NONE'::\"ExerciseMediaType\""),
    )
    gif_url: Mapped[str | None] = mapped_column("gifUrl", Text, nullable=True)
    video_url: Mapped[str | None] = mapped_column("videoUrl", Text, nullable=True)
    demo_url: Mapped[str | None] = mapped_column("demoUrl", Text, nullable=True)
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
