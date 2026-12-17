from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.modules.stays.schemas import CheckInEligibility

ReservationStatusLiteral = Literal[
    "confirmed", "checked_in", "checked_out", "cancelled"
]


class PublicAvailableRoom(BaseModel):
    room_id: uuid.UUID
    room_number: str
    room_type_id: uuid.UUID
    room_type_name: str
    capacity: int
    nightly_rate_paise: int
    nights: int
    estimated_total_paise: int


class PublicAvailabilityResponse(BaseModel):
    hotel_id: uuid.UUID
    hotel_name: str
    hotel_slug: str
    currency: str
    timezone: str
    arrival_date: date
    departure_date: date
    guests: int
    nights: int
    available_rooms: list[PublicAvailableRoom]


class PublicReservationCreate(BaseModel):
    room_id: uuid.UUID
    arrival_date: date
    departure_date: date
    guests: int = Field(ge=1, le=20)
    guest_name: str = Field(min_length=1, max_length=120)
    guest_email: str | None = Field(default=None, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class PublicReservationOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    hotel_name: str
    hotel_slug: str
    room_id: uuid.UUID
    room_number: str
    room_type_name: str
    arrival_date: date
    departure_date: date
    guests_count: int
    status: ReservationStatusLiteral
    nightly_rate_snapshot: int
    nights: int
    estimated_total_paise: int
    booking_reference: str
    created_at: datetime


class ReservationOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    guest_id: uuid.UUID
    guest_name: str
    guest_email: str | None = None
    guest_phone: str | None = None
    room_id: uuid.UUID
    room_number: str
    room_type_name: str
    arrival_date: date
    departure_date: date
    guests_count: int
    status: ReservationStatusLiteral
    nightly_rate_snapshot: int
    nights: int
    estimated_total_paise: int
    booking_reference: str
    stay_id: uuid.UUID | None = None
    check_in_eligibility: CheckInEligibility | None = None
    created_at: datetime
    updated_at: datetime


class ReservationListResponse(BaseModel):
    items: list[ReservationOut]
    total: int
    limit: int
    offset: int
