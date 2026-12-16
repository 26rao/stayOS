import uuid

from sqlalchemy import Boolean, CheckConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

STAFF_ROLES = (
    "owner",
    "manager",
    "reception",
    "kitchen",
    "housekeeping",
    "maintenance",
)


class Membership(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("hotel_id", "auth_user_id", name="uq_memberships_hotel_user"),
        UniqueConstraint("id", "hotel_id", name="uq_memberships_id_hotel"),
        CheckConstraint(
            "role IN ('owner', 'manager', 'reception', 'kitchen', 'housekeeping', 'maintenance')",
            name="role_valid",
        ),
    )

    auth_user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default="true",
    )
