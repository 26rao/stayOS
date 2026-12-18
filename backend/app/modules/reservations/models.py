from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

RESERVATION_STATUSES = ("confirmed", "checked_in", "checked_out", "cancelled")
BLOCKING_RESERVATION_STATUSES = ("confirmed", "checked_in")


class Guest(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "guests"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_guests_id_hotel"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)

    reservations: Mapped[list["Reservation"]] = relationship(
        back_populates="guest",
        overlaps="reservations",
    )


class BookingGroup(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "booking_groups"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_booking_groups_id_hotel"),
        UniqueConstraint("hotel_id", "booking_reference", name="uq_booking_groups_hotel_ref"),
        UniqueConstraint("hotel_id", "idempotency_key", name="uq_booking_groups_hotel_key"),
        CheckConstraint("departure_date > arrival_date", name="departure_after_arrival"),
        CheckConstraint("guests_count BETWEEN 1 AND 20", name="guests_valid"),
    )

    booking_reference: Mapped[str] = mapped_column(String(24), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    arrival_date: Mapped[date] = mapped_column(Date, nullable=False)
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    guests_count: Mapped[int] = mapped_column(Integer, nullable=False)


class Reservation(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "reservations"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_reservations_id_hotel"),
        UniqueConstraint(
            "hotel_id", "booking_reference", name="uq_reservations_hotel_ref"
        ),
        UniqueConstraint(
            "hotel_id",
            "idempotency_key",
            name="uq_reservations_hotel_idempotency_key",
        ),
        ForeignKeyConstraint(
            ["booking_group_id", "hotel_id"],
            ["booking_groups.id", "booking_groups.hotel_id"],
            ondelete="RESTRICT",
            name="fk_reservations_booking_group_hotel",
        ),
        ForeignKeyConstraint(
            ["guest_id", "hotel_id"],
            ["guests.id", "guests.hotel_id"],
            ondelete="RESTRICT",
            name="fk_reservations_guest_hotel",
        ),
        ForeignKeyConstraint(
            ["room_id", "hotel_id"],
            ["rooms.id", "rooms.hotel_id"],
            ondelete="RESTRICT",
            name="fk_reservations_room_hotel",
        ),
        CheckConstraint(
            "departure_date > arrival_date",
            name="departure_after_arrival",
        ),
        CheckConstraint(
            "nightly_rate_snapshot >= 0",
            name="rate_snapshot_non_negative",
        ),
        CheckConstraint("extra_beds BETWEEN 0 AND 19 AND extra_bed_rate_snapshot >= 0", name="extra_bed_snapshot_valid"),
        CheckConstraint(
            "guests_count >= 1",
            name="guests_count_positive",
        ),
        CheckConstraint(
            "status IN ('confirmed', 'checked_in', 'checked_out', 'cancelled')",
            name="status_valid",
        ),
        ExcludeConstraint(
            ("room_id", "="),
            (text("daterange(arrival_date, departure_date, '[)')"), "&&"),
            name="ex_reservations_no_overlap",
            using="gist",
            where=text("status IN ('confirmed', 'checked_in')"),
        ),
    )

    booking_group_id: Mapped[uuid.UUID | None] = mapped_column(PG_UUID(as_uuid=True), index=True)
    guest_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )
    arrival_date: Mapped[date] = mapped_column(Date, nullable=False)
    departure_date: Mapped[date] = mapped_column(Date, nullable=False)
    guests_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="confirmed",
        server_default="confirmed",
    )
    nightly_rate_snapshot: Mapped[int] = mapped_column(Integer, nullable=False)
    extra_beds: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    extra_bed_rate_snapshot: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    booking_reference: Mapped[str] = mapped_column(String(24), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    request_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)

    guest: Mapped["Guest"] = relationship(
        back_populates="reservations",
        overlaps="reservations",
    )
