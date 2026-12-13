from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Integer,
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

INVOICE_STATUSES = ("draft", "finalized", "paid")
INVOICE_SOURCE_TYPES = ("room_night", "order", "adjustment")
PAYMENT_PROVIDERS = ("manual_demo", "razorpay")
PAYMENT_STATUSES = ("pending", "captured", "failed")


class Invoice(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "invoices"
    __table_args__ = (
        UniqueConstraint("stay_id", name="uq_invoices_stay_id"),
        UniqueConstraint("id", "hotel_id", name="uq_invoices_id_hotel"),
        ForeignKeyConstraint(
            ["stay_id", "hotel_id"],
            ["stays.id", "stays.hotel_id"],
            ondelete="RESTRICT",
            name="fk_invoices_stay_hotel",
        ),
        CheckConstraint(
            "status IN ('draft', 'finalized', 'paid')",
            name="status_valid",
        ),
        CheckConstraint("total_paise >= 0", name="total_non_negative"),
    )

    stay_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="draft", server_default="draft"
    )
    total_paise: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    finalized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    lines: Mapped[list["InvoiceLine"]] = relationship(
        back_populates="invoice",
        cascade="all, delete-orphan",
        overlaps="lines",
    )
    payments: Mapped[list["Payment"]] = relationship(
        back_populates="invoice",
        overlaps="payments",
    )


class InvoiceLine(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        UniqueConstraint(
            "invoice_id",
            "source_type",
            "source_id",
            name="uq_invoice_lines_invoice_source",
        ),
        ForeignKeyConstraint(
            ["invoice_id", "hotel_id"],
            ["invoices.id", "invoices.hotel_id"],
            ondelete="CASCADE",
            name="fk_invoice_lines_invoice_hotel",
        ),
        CheckConstraint(
            "source_type IN ('room_night', 'order', 'adjustment')",
            name="source_type_valid",
        ),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)

    invoice: Mapped["Invoice"] = relationship(
        back_populates="lines",
        overlaps="lines",
    )


class Payment(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("provider_reference", name="uq_payments_provider_reference"),
        UniqueConstraint(
            "provider",
            "provider_event_id",
            name="uq_payments_provider_event",
        ),
        ForeignKeyConstraint(
            ["invoice_id", "hotel_id"],
            ["invoices.id", "invoices.hotel_id"],
            ondelete="RESTRICT",
            name="fk_payments_invoice_hotel",
        ),
        CheckConstraint("amount_paise > 0", name="amount_positive"),
        CheckConstraint(
            "provider IN ('manual_demo', 'razorpay')",
            name="provider_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'captured', 'failed')",
            name="status_valid",
        ),
    )

    invoice_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    provider_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    provider_order_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    provider_event_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="captured", server_default="captured"
    )

    invoice: Mapped["Invoice"] = relationship(
        back_populates="payments",
        overlaps="payments",
    )
