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
    extra_beds: int = 0
    extra_bed_rate_snapshot: int = 0
    nights: int
    estimated_total_paise: int
    booking_reference: str
    created_at: datetime


class BookingRoomSelection(BaseModel):
    room_id: uuid.UUID
    arrival_date: date
    departure_date: date
    guests: int = Field(ge=1, le=20)
    extra_beds: int = Field(default=0, ge=0, le=19)


class BookingRoomQuote(BookingRoomSelection):
    room_number: str
    room_type_name: str
    capacity: int
    nightly_rate_paise: int
    extra_bed_nightly_rate_paise: int = 0
    total_paise: int


class BookingPlan(BaseModel):
    kind: Literal["group", "extra_bed", "split", "flexible"]
    arrival_date: date
    departure_date: date
    total_paise: int
    rooms: list[BookingRoomQuote]
    priority: Literal["cheapest", "fewest_rooms", "closest_dates", "room_fit", "single_transfer"]


class BookingOptions(BaseModel):
    currency: str
    options: list[BookingPlan]


class GroupReservationCreate(BaseModel):
    arrival_date: date
    departure_date: date
    guests: int = Field(ge=1, le=20)
    rooms: list[BookingRoomSelection] = Field(min_length=1, max_length=20)
    expected_total_paise: int = Field(ge=0)
    guest_name: str = Field(min_length=1, max_length=120)
    guest_email: str | None = Field(default=None, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)


class GroupReservationOut(BaseModel):
    id: uuid.UUID
    booking_reference: str
    hotel_name: str
    arrival_date: date
    departure_date: date
    guests: int
    currency: str
    total_paise: int
    rooms: list[PublicReservationOut]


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
    group_booking_reference: str | None = None
    stay_id: uuid.UUID | None = None
    check_in_eligibility: CheckInEligibility | None = None
    created_at: datetime
    updated_at: datetime


class ReservationListResponse(BaseModel):
    items: list[ReservationOut]
    total: int
    limit: int
    offset: int
