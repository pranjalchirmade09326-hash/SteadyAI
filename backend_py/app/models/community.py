from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import PostType, ReactionType, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.challenge import Challenge, CommunityGroup
    from app.models.user import User


class Post(Base):
    __tablename__ = "Post"
    __table_args__ = (Index("Post_parentPostId_idx", "parentPostId"),)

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

    author: Mapped[User] = relationship(back_populates="posts")
    group: Mapped[CommunityGroup] = relationship(back_populates="posts")
    challenge: Mapped[Challenge | None] = relationship(back_populates="posts")
    parent_post: Mapped[Post | None] = relationship(remote_side="Post.id", back_populates="replies")
    replies: Mapped[list[Post]] = relationship(back_populates="parent_post", passive_deletes=True)
    reactions: Mapped[list[Reaction]] = relationship(back_populates="post", passive_deletes=True)


class Reaction(Base):
    __tablename__ = "Reaction"
    __table_args__ = (Index("Reaction_postId_userId_key", "postId", "userId", unique=True),)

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

    post: Mapped[Post] = relationship(back_populates="reactions")
    user: Mapped[User] = relationship(back_populates="reactions")
