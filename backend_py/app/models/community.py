from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow
from app.models.enums import PostType, ReactionType, pg_enum
from app.models.types import UtcNaive


class Post(Base):
    __tablename__ = "Post"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    author_id: Mapped[uuid.UUID] = mapped_column(
        "authorId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    group_id: Mapped[uuid.UUID] = mapped_column(
        "groupId",
        Uuid(as_uuid=True),
        ForeignKey("CommunityGroup.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    challenge_id: Mapped[uuid.UUID | None] = mapped_column(
        "challengeId",
        Uuid(as_uuid=True),
        ForeignKey("Challenge.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    parent_post_id: Mapped[uuid.UUID | None] = mapped_column(
        "parentPostId",
        Uuid(as_uuid=True),
        ForeignKey("Post.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    type: Mapped[PostType] = mapped_column("type", pg_enum(PostType, "PostType"), nullable=False)
    content: Mapped[str] = mapped_column("content", Text, nullable=False)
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


class Reaction(Base):
    __tablename__ = "Reaction"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    post_id: Mapped[uuid.UUID] = mapped_column(
        "postId",
        Uuid(as_uuid=True),
        ForeignKey("Post.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    type: Mapped[ReactionType] = mapped_column(
        "type",
        pg_enum(ReactionType, "ReactionType"),
        nullable=False,
        default=ReactionType.LIKE,
        server_default=text("'LIKE'::\"ReactionType\""),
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
