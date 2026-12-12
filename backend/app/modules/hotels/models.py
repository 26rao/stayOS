import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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

ROOM_STATUSES = ("ready", "dirty", "out_of_service")


class Hotel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "hotels"

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="Asia/Kolkata",
        server_default="Asia/Kolkata",
    )
    currency: Mapped[str] = mapped_column(
        String(3),
        nullable=False,
        default="INR",
        server_default="INR",
    )
    active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )

    room_types: Mapped[list["RoomType"]] = relationship(
        back_populates="hotel",
        cascade="all, delete-orphan",
    )
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="hotel",
        cascade="all, delete-orphan",
        overlaps="room_type,rooms",
    )


class RoomType(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "room_types"
    __table_args__ = (
        UniqueConstraint("hotel_id", "name", name="uq_room_types_hotel_name"),
        UniqueConstraint("id", "hotel_id", name="uq_room_types_id_hotel"),
        CheckConstraint("capacity >= 1", name="capacity_positive"),
        CheckConstraint("nightly_rate_paise >= 0", name="rate_non_negative"),
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    nightly_rate_paise: Mapped[int] = mapped_column(Integer, nullable=False)

    hotel: Mapped["Hotel"] = relationship(back_populates="room_types")
    rooms: Mapped[list["Room"]] = relationship(
        back_populates="room_type",
        overlaps="hotel,rooms",
    )


class Room(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "rooms"
    __table_args__ = (
        UniqueConstraint("hotel_id", "number", name="uq_rooms_hotel_number"),
        UniqueConstraint("id", "hotel_id", name="uq_rooms_id_hotel"),
        ForeignKeyConstraint(
            ["type_id", "hotel_id"],
            ["room_types.id", "room_types.hotel_id"],
            ondelete="RESTRICT",
            name="fk_rooms_type_hotel",
        ),
        CheckConstraint(
            "operational_status IN ('ready', 'dirty', 'out_of_service')",
            name="operational_status_valid",
        ),
    )

    type_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )
    number: Mapped[str] = mapped_column(String(20), nullable=False)
    operational_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="ready",
        server_default="ready",
    )

    hotel: Mapped["Hotel"] = relationship(
        back_populates="rooms",
        overlaps="room_type,rooms",
    )
    room_type: Mapped["RoomType"] = relationship(
        back_populates="rooms",
        overlaps="hotel,rooms",
    )
