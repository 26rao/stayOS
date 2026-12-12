from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import (
    Base,
    TenantOwnedMixin,
    TimestampMixin,
    UUIDPrimaryKeyMixin,
)

CATEGORY_TO_DEPARTMENT: dict[str, str] = {
    "housekeeping": "housekeeping",
    "towels": "housekeeping",
    "cleaning": "housekeeping",
    "amenities": "housekeeping",
    "maintenance": "maintenance",
    "plumbing": "maintenance",
    "electrical": "maintenance",
    "hvac": "maintenance",
}

REQUEST_PRIORITIES = ("low", "normal", "high", "urgent")
REQUEST_STATUSES = ("open", "assigned", "in_progress", "completed")
TASK_DEPARTMENTS = ("housekeeping", "maintenance")
TASK_STATUSES = ("pending", "assigned", "in_progress", "completed")


class ServiceRequest(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "service_requests"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_service_requests_id_hotel"),
        ForeignKeyConstraint(
            ["stay_id", "hotel_id"],
            ["stays.id", "stays.hotel_id"],
            ondelete="RESTRICT",
            name="fk_service_requests_stay_hotel",
        ),
        CheckConstraint(
            "category IN ('housekeeping', 'towels', 'cleaning', 'amenities', 'maintenance', 'plumbing', 'electrical', 'hvac')",
            name="category_valid",
        ),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high', 'urgent')",
            name="priority_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'assigned', 'in_progress', 'completed')",
            name="status_valid",
        ),
    )

    stay_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    priority: Mapped[str] = mapped_column(
        String(16), nullable=False, default="normal", server_default="normal"
    )
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="open", server_default="open"
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StaffTask(UUIDPrimaryKeyMixin, TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "staff_tasks"
    __table_args__ = (
        UniqueConstraint("id", "hotel_id", name="uq_staff_tasks_id_hotel"),
        ForeignKeyConstraint(
            ["request_id", "hotel_id"],
            ["service_requests.id", "service_requests.hotel_id"],
            ondelete="CASCADE",
            name="fk_staff_tasks_request_hotel",
        ),
        ForeignKeyConstraint(
            ["room_id", "hotel_id"],
            ["rooms.id", "rooms.hotel_id"],
            ondelete="RESTRICT",
            name="fk_staff_tasks_room_hotel",
        ),
        ForeignKeyConstraint(
            ["assigned_membership_id", "hotel_id"],
            ["memberships.id", "memberships.hotel_id"],
            ondelete="RESTRICT",
            name="fk_staff_tasks_membership_hotel",
        ),
        CheckConstraint(
            "department IN ('housekeeping', 'maintenance')",
            name="department_valid",
        ),
        CheckConstraint(
            "status IN ('pending', 'assigned', 'in_progress', 'completed')",
            name="status_valid",
        ),
    )

    request_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    room_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), nullable=False, index=True
    )
    assigned_membership_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), nullable=True, index=True
    )
    department: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", server_default="pending"
    )
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    escalated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
