from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Double, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, utcnow
from app.models.enums import CoachFeedbackStatus, PurchaseStatus, StoreOrderStatus, pg_enum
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
    category: Mapped[str] = mapped_column(
        "category",
        Text,
        nullable=False,
        default="Wellness Essentials",
        server_default=text("'Wellness Essentials'::text"),
    )
    image_url: Mapped[str | None] = mapped_column("imageUrl", Text, nullable=True)
    image_gallery: Mapped[list[str]] = mapped_column(
        "imageGallery",
        ARRAY(Text),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::text[]"),
    )
    rating: Mapped[float] = mapped_column(
        "rating",
        Double,
        nullable=False,
        default=4.8,
        server_default=text("4.8"),
    )
    review_count: Mapped[int] = mapped_column(
        "reviewCount",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    benefits: Mapped[list[str]] = mapped_column(
        "benefits",
        ARRAY(Text),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::text[]"),
    )
    materials: Mapped[str | None] = mapped_column("materials", Text, nullable=True)
    is_featured: Mapped[bool] = mapped_column(
        "isFeatured",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_new_arrival: Mapped[bool] = mapped_column(
        "isNewArrival",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    ingredients_or_materials: Mapped[str | None] = mapped_column("ingredientsOrMaterials", Text, nullable=True)
    gallery_urls: Mapped[list[str]] = mapped_column(
        "galleryUrls",
        ARRAY(Text),
        nullable=False,
        default=list,
        server_default=text("ARRAY[]::text[]"),
    )
    short_description: Mapped[str | None] = mapped_column("shortDescription", Text, nullable=True)
    stock_count: Mapped[int] = mapped_column(
        "stockCount",
        Integer,
        nullable=False,
        default=50,
        server_default=text("50"),
    )
    is_popular: Mapped[bool] = mapped_column(
        "isPopular",
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_recommended: Mapped[bool] = mapped_column(
        "isRecommended",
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

    creator: Mapped[User] = relationship(back_populates="products")
    purchases: Mapped[list[Purchase]] = relationship(back_populates="product", passive_deletes=True)
    coach_feedback_requests: Mapped[list[CoachFeedbackRequest]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
    cart_items: Mapped[list[StoreCartItem]] = relationship(back_populates="product", passive_deletes=True)
    order_items: Mapped[list[StoreOrderItem]] = relationship(back_populates="product")
    wishlist_items: Mapped[list[WishlistItem]] = relationship(back_populates="product", passive_deletes=True)


class Purchase(Base):
    __tablename__ = "Purchase"
    __table_args__ = (Index("Purchase_buyerId_orderId_idx", "buyerId", "orderId"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column("orderId", Uuid(as_uuid=True), nullable=False, default=uuid.uuid4)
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
    customer_name: Mapped[str | None] = mapped_column("customerName", Text, nullable=True)
    customer_email: Mapped[str | None] = mapped_column("customerEmail", Text, nullable=True)
    delivery_address: Mapped[str | None] = mapped_column("deliveryAddress", Text, nullable=True)
    delivery_city: Mapped[str | None] = mapped_column("deliveryCity", Text, nullable=True)
    delivery_postal_code: Mapped[str | None] = mapped_column("deliveryPostalCode", Text, nullable=True)
    delivery_country: Mapped[str | None] = mapped_column("deliveryCountry", Text, nullable=True)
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


class StoreCartItem(Base):
    """Shopping cart line item mapped to Prisma's ``"CartItem"`` table (@@map("CartItem"))."""

    __tablename__ = "CartItem"
    __table_args__ = (
        Index("CartItem_userId_productId_key", "userId", "productId", unique=True),
        Index("CartItem_userId_idx", "userId"),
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
    quantity: Mapped[int] = mapped_column(
        "quantity",
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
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

    user: Mapped[User] = relationship(back_populates="cart_items")
    product: Mapped[Product] = relationship(back_populates="cart_items")


class StoreOrder(Base):
    __tablename__ = "StoreOrder"
    __table_args__ = (
        Index("StoreOrder_orderNumber_key", "orderNumber", unique=True),
        Index("StoreOrder_userId_createdAt_idx", "userId", "createdAt"),
    )

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        "userId",
        Uuid(as_uuid=True),
        ForeignKey("User.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    order_number: Mapped[str] = mapped_column("orderNumber", Text, nullable=False)
    status: Mapped[StoreOrderStatus] = mapped_column(
        "status",
        pg_enum(StoreOrderStatus, "StoreOrderStatus"),
        nullable=False,
        default=StoreOrderStatus.CONFIRMED,
        server_default=text("'CONFIRMED'::\"StoreOrderStatus\""),
    )
    subtotal_cents: Mapped[int] = mapped_column("subtotalCents", Integer, nullable=False)
    shipping_cents: Mapped[int] = mapped_column(
        "shippingCents",
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    total_cents: Mapped[int] = mapped_column("totalCents", Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        "currency",
        Text,
        nullable=False,
        default="USD",
        server_default=text("'USD'::text"),
    )
    customer_name: Mapped[str] = mapped_column("customerName", Text, nullable=False)
    customer_email: Mapped[str] = mapped_column("customerEmail", Text, nullable=False)
    customer_phone: Mapped[str | None] = mapped_column("customerPhone", Text, nullable=True)
    shipping_address: Mapped[str] = mapped_column("shippingAddress", Text, nullable=False)
    city: Mapped[str] = mapped_column("city", Text, nullable=False)
    state: Mapped[str] = mapped_column("state", Text, nullable=False)
    postal_code: Mapped[str] = mapped_column("postalCode", Text, nullable=False)
    country: Mapped[str] = mapped_column(
        "country",
        Text,
        nullable=False,
        default="United States",
        server_default=text("'United States'::text"),
    )
    payment_method_label: Mapped[str] = mapped_column(
        "paymentMethodLabel",
        Text,
        nullable=False,
        default="Demo Checkout (No Charge)",
        server_default=text("'Demo Checkout (No Charge)'::text"),
    )
    is_demo_order: Mapped[bool] = mapped_column(
        "isDemoOrder",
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

    user: Mapped[User] = relationship(back_populates="store_orders")
    items: Mapped[list[StoreOrderItem]] = relationship(back_populates="order", passive_deletes=True)


class StoreOrderItem(Base):
    __tablename__ = "StoreOrderItem"
    __table_args__ = (Index("StoreOrderItem_orderId_idx", "orderId"),)

    id: Mapped[uuid.UUID] = mapped_column("id", Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    order_id: Mapped[uuid.UUID] = mapped_column(
        "orderId",
        Uuid(as_uuid=True),
        ForeignKey("StoreOrder.id", ondelete="CASCADE", onupdate="CASCADE"),
        nullable=False,
    )
    product_id: Mapped[uuid.UUID] = mapped_column(
        "productId",
        Uuid(as_uuid=True),
        ForeignKey("Product.id", onupdate="CASCADE"),
        nullable=False,
    )
    product_name: Mapped[str] = mapped_column("productName", Text, nullable=False)
    product_image_url: Mapped[str | None] = mapped_column("productImageUrl", Text, nullable=True)
    unit_price_cents: Mapped[int] = mapped_column("unitPriceCents", Integer, nullable=False)
    quantity: Mapped[int] = mapped_column("quantity", Integer, nullable=False)
    total_cents: Mapped[int] = mapped_column("totalCents", Integer, nullable=False)

    order: Mapped[StoreOrder] = relationship(back_populates="items")
    product: Mapped[Product] = relationship(back_populates="order_items")


class WishlistItem(Base):
    __tablename__ = "WishlistItem"
    __table_args__ = (
        Index("WishlistItem_userId_productId_key", "userId", "productId", unique=True),
        Index("WishlistItem_userId_idx", "userId"),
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
    created_at: Mapped[datetime] = mapped_column(
        "createdAt",
        UtcNaive(),
        nullable=False,
        default=utcnow,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    user: Mapped[User] = relationship(back_populates="wishlist_items")
    product: Mapped[Product] = relationship(back_populates="wishlist_items")
