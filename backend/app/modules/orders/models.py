from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

ORDER_STATUSES = (
    "placed",
    "accepted",
    "preparing",
    "ready",
    "delivered",
    "cancelled",
)


class MenuItem(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "menu_items"
    __table_args__ = (
        UniqueConstraint("hotel_id", "name", name="uq_menu_items_hotel_name"),
        UniqueConstraint("id", "hotel_id", name="uq_menu_items_id_hotel"),
        CheckConstraint("price_paise >= 0", name="price_non_negative"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    available: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )


class InventoryItem(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("hotel_id", "name", name="uq_inventory_items_hotel_name"),
        UniqueConstraint("id", "hotel_id", name="uq_inventory_items_id_hotel"),
        CheckConstraint("quantity >= 0", name="quantity_non_negative"),
        CheckConstraint(
            "reorder_threshold >= 0", name="reorder_threshold_non_negative"
        ),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    unit: Mapped[str] = mapped_column(String(32), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reorder_threshold: Mapped[Decimal] = mapped_column(
        Numeric(12, 3), nullable=False, default=Decimal("0"), server_default="0"
    )


class Recipe(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "recipes"
    __table_args__ = (
        UniqueConstraint(
            "hotel_id",
            "menu_item_id",
            "inventory_item_id",
            name="uq_recipes_hotel_menu_inv",
        ),
        ForeignKeyConstraint(
            ["menu_item_id", "hotel_id"],
            ["menu_items.id", "menu_items.hotel_id"],
            ondelete="CASCADE",
            name="fk_recipes_menu_item_hotel",
        ),
        ForeignKeyConstraint(
            ["inventory_item_id", "hotel_id"],
            ["inventory_items.id", "inventory_items.hotel_id"],
            ondelete="RESTRICT",
            name="fk_recipes_inventory_item_hotel",
        ),
        CheckConstraint("quantity_per_item > 0", name="qty_per_item_positive"),
    )

    menu_item_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    inventory_item_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    quantity_per_item: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)


class Order(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_orders_id_hotel"),
        UniqueConstraint(
            "hotel_id",
            "stay_id",
            "idempotency_key",
            name="uq_orders_stay_idempotency",
        ),
        ForeignKeyConstraint(
            ["stay_id", "hotel_id"],
            ["stays.id", "stays.hotel_id"],
            ondelete="RESTRICT",
            name="fk_orders_stay_hotel",
        ),
        CheckConstraint("total_paise >= 0", name="total_non_negative"),
        CheckConstraint(
            "status IN ('placed', 'accepted', 'preparing', 'ready', 'delivered', 'cancelled')",
            name="status_valid",
        ),
    )

    stay_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="placed", server_default="placed"
    )
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order",
        cascade="all, delete-orphan",
        overlaps="items",
    )


class OrderItem(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint(
            "hotel_id", "order_id", "menu_item_id", name="uq_order_items_order_menu"
        ),
        ForeignKeyConstraint(
            ["order_id", "hotel_id"],
            ["orders.id", "orders.hotel_id"],
            ondelete="CASCADE",
            name="fk_order_items_order_hotel",
        ),
        ForeignKeyConstraint(
            ["menu_item_id", "hotel_id"],
            ["menu_items.id", "menu_items.hotel_id"],
            ondelete="RESTRICT",
            name="fk_order_items_menu_item_hotel",
        ),
        CheckConstraint("quantity >= 1", name="quantity_positive"),
        CheckConstraint("unit_price_snapshot >= 0", name="unit_price_non_negative"),
    )

    order_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    menu_item_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)

    order: Mapped["Order"] = relationship(
        back_populates="items",
        overlaps="items",
    )


class InventoryMovement(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "inventory_movements"
    __table_args__ = (
        UniqueConstraint(
            "hotel_id",
            "source_id",
            "item_id",
            "reason",
            name="uq_inv_movements_source_item_reason",
        ),
        ForeignKeyConstraint(
            ["item_id", "hotel_id"],
            ["inventory_items.id", "inventory_items.hotel_id"],
            ondelete="RESTRICT",
            name="fk_inv_movements_item_hotel",
        ),
        CheckConstraint(
            "reason IN ('order_reserve', 'order_cancel_restore', 'manual_adjustment', 'restock')",
            name="reason_valid",
        ),
    )

    item_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    delta: Mapped[Decimal] = mapped_column(Numeric(12, 3), nullable=False)
    reason: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
