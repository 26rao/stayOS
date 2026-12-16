from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    actor_auth_user_id: uuid.UUID | None = None
    actor_role: str
    action: str
    entity_type: str
    entity_id: uuid.UUID
    metadata_json: dict[str, Any]
    created_at: datetime


class AuditLogListResponse(BaseModel):
    items: list[AuditLogOut]
    total: int
    limit: int
    offset: int


class FeedbackLinkOut(BaseModel):
    stay_id: uuid.UUID
    expires_at: datetime
    feedback_token: str
    feedback_path: str


class PublicFeedbackContextOut(BaseModel):
    hotel_name: str
    room_number: str
    arrival_date: date
    departure_date: date
    expires_at: datetime


class PublicFeedbackSubmitRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    rating: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    stay_id: uuid.UUID
    room_number: str
    guest_name: str
    rating: int
    comment: str | None = None
    created_at: datetime


class FeedbackSubmitOut(BaseModel):
    id: uuid.UUID
    stay_id: uuid.UUID
    rating: int
    comment: str | None = None
    created_at: datetime


class FeedbackListResponse(BaseModel):
    items: list[FeedbackOut]
    average_rating: float | None = None
    total: int
    limit: int
    offset: int


class LowStockItemSummary(BaseModel):
    id: uuid.UUID
    name: str
    unit: str
    quantity: Decimal
    reorder_threshold: Decimal


class BookingTrendPoint(BaseModel):
    date: date
    bookings: int
    cancelled: int


class DepartmentPerformance(BaseModel):
    department: str
    tasks: int
    completed: int
    avg_response_seconds: float | None


class OwnerAnalyticsOut(BaseModel):
    hotel_id: uuid.UUID
    currency: str
    start_date: date
    end_date: date
    window_nights: int
    revenue_recognition_policy: str
    total_rooms: int
    sellable_rooms: int
    sellable_room_nights: int
    occupied_room_nights: int
    sold_room_nights: int
    cancelled_bookings_excluded: int
    room_revenue_paise: int
    room_service_revenue_paise: int
    collected_payments_paise: int
    occupancy_rate: float | None = None
    adr_paise: float | None = None
    revpar_paise: float | None = None
    total_tasks: int
    completed_tasks: int
    avg_task_response_seconds: float | None = None
    avg_task_completion_seconds: float | None = None
    feedback_count: int
    average_rating: float | None = None
    low_stock_count: int
    low_stock_items: list[LowStockItemSummary]
    booking_trend: list[BookingTrendPoint]
    department_performance: list[DepartmentPerformance]
