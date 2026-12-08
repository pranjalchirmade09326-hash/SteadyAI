from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import CoachFeedbackStatus, PurchaseStatus, pg_enum
from app.models.types import UtcNaive

if TYPE_CHECKING:
    from app.models.user import User


class Product(Base):
    __tablename__ = "Product"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    creator_id: Mapped[uuid.UUID] = mapped_column(
        "creatorId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column("name", Text, nullable=False)
    description: Mapped[str | None] = mapped_column("description", Text, nullable=True)
    price_cents: Mapped[int] = mapped_column("priceCents", Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        "currency",
        Text,
        nullable=False,
        default="USD",
        server_default=text("'USD'::text"),
    )
    is_active: Mapped[bool] = mapped_column(
        "isActive",
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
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

    creator: Mapped[User] = relationship(back_populates="products")
    purchases: Mapped[list[Purchase]] = relationship(back_populates="product", passive_deletes=True)
    coach_feedback_requests: Mapped[list[CoachFeedbackRequest]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )


class Purchase(Base):
    __tablename__ = "Purchase"

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    buyer_id: Mapped[uuid.UUID] = mapped_column(
        "buyerId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        "productId",
        Uuid(as_uuid=True),
        ForeignKey("Product.id", ondelete="RESTRICT", onupdate="CASCADE"),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(
        "quantity",
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    total_cents: Mapped[int] = mapped_column("totalCents", Integer, nullable=False)
    status: Mapped[PurchaseStatus] = mapped_column(
        "status",
        pg_enum(PurchaseStatus, "PurchaseStatus"),
        nullable=False,
        default=PurchaseStatus.PENDING,
        server_default=text("'PENDING'::\"PurchaseStatus\""),
    )
    purchased_at: Mapped[datetime] = mapped_column(
        "purchasedAt",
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

    buyer: Mapped[User] = relationship(back_populates="purchases")
    product: Mapped[Product] = relationship(back_populates="purchases")
    coach_feedback_requests: Mapped[list[CoachFeedbackRequest]] = relationship(
        back_populates="purchase",
        passive_deletes=True,
    )


class CoachFeedbackRequest(Base):
    __tablename__ = "CoachFeedbackRequest"
    __table_args__ = (
        Index("CoachFeedbackRequest_userId_createdAt_idx", "userId", "createdAt"),
        Index("CoachFeedbackRequest_status_createdAt_idx", "status", "createdAt"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        "productId",
        Uuid(as_uuid=True),
        ForeignKey("Product.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    purchase_id: Mapped[uuid.UUID | None] = mapped_column(
        "purchaseId",
        Uuid(as_uuid=True),
        ForeignKey("Purchase.id", ondelete="SET NULL", onupdate="CASCADE"),
        nullable=True,
    )
    topic: Mapped[str] = mapped_column("topic", Text, nullable=False)
    context: Mapped[str | None] = mapped_column("context", Text, nullable=True)
    preferred_outcome: Mapped[str | None] = mapped_column("preferredOutcome", Text, nullable=True)
    status: Mapped[CoachFeedbackStatus] = mapped_column(
        "status",
        pg_enum(CoachFeedbackStatus, "CoachFeedbackStatus"),
        nullable=False,
        default=CoachFeedbackStatus.REQUESTED,
        server_default=text("'REQUESTED'::\"CoachFeedbackStatus\""),
    )
    coach_reply: Mapped[str | None] = mapped_column("coachReply", Text, nullable=True)
    responded_at: Mapped[datetime | None] = mapped_column("respondedAt", UtcNaive(), nullable=True)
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

    user: Mapped[User] = relationship(back_populates="coach_feedback_requests")
    product: Mapped[Product] = relationship(back_populates="coach_feedback_requests")
    purchase: Mapped[Purchase | None] = relationship(back_populates="coach_feedback_requests")
