from __future__ import annotations

import uuid
from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class CheckInEligibility(StrEnum):
    READY = "ready"
    NOT_YET = "arrival_not_reached"
    ENDED = "stay_window_ended"
    OCCUPIED = "room_occupied"
    DIRTY = "cleaning_required"
    MAINTENANCE = "maintenance_unavailable"
    CHECKED_IN = "already_checked_in"
    CLOSED = "reservation_closed"


class StayOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    reservation_id: uuid.UUID
    room_id: uuid.UUID
    room_number: str
    guest_name: str
    arrival_date: date
    departure_date: date
    booking_reference: str
    checked_in_at: datetime
    checked_out_at: datetime | None = None


class GuestCredentialIssueRequest(BaseModel):
    ttl_minutes: int = Field(default=60, ge=1, le=1440)


class GuestCredentialIssueOut(BaseModel):
    guest_session_id: uuid.UUID
    stay_id: uuid.UUID
    room_number: str
    credential: str
    expires_at: datetime
    access_url: str


class GuestSessionExchangeRequest(BaseModel):
    credential: str = Field(min_length=1, max_length=256)
    hotel_slug: str | None = Field(default=None, max_length=80)
    room_number: str | None = Field(default=None, max_length=20)


class GuestSessionExchangeOut(BaseModel):
    session_token: str
    expires_at: datetime
    stay_id: uuid.UUID
    hotel_id: uuid.UUID
    hotel_name: str
    room_number: str
    csrf_token: str | None = None


class GuestMeOut(BaseModel):
    stay_id: uuid.UUID
    hotel_id: uuid.UUID
    hotel_name: str
    hotel_slug: str
    room_id: uuid.UUID
    room_number: str
    guest_name: str
    arrival_date: date
    departure_date: date
    booking_reference: str
    checked_in_at: datetime
    expires_at: datetime


class RoomQrOut(BaseModel):
    hotel_id: uuid.UUID
    room_id: uuid.UUID
    room_number: str
    access_url: str
    svg: str


class PublicRoomAccessInfoOut(BaseModel):
    hotel_name: str
    hotel_slug: str
    room_number: str
