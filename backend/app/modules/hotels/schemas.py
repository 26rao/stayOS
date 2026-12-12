import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OperationalStatusLiteral = Literal["ready", "dirty", "out_of_service"]


class HotelOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    timezone: str
    currency: str
    active: bool
    role: str


class HotelListResponse(BaseModel):
    items: list[HotelOut]
    total: int
    limit: int
    offset: int


class RoomTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    name: str
    capacity: int
    nightly_rate_paise: int


class RoomTypeListResponse(BaseModel):
    items: list[RoomTypeOut]
    total: int
    limit: int
    offset: int


class RoomOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    type_id: uuid.UUID
    room_type_name: str
    capacity: int
    nightly_rate_paise: int
    number: str
    operational_status: OperationalStatusLiteral
    created_at: datetime
    updated_at: datetime


class RoomListResponse(BaseModel):
    items: list[RoomOut]
    total: int
    limit: int
    offset: int


class RoomCreate(BaseModel):
    type_id: uuid.UUID
    number: str = Field(min_length=1, max_length=20)
    operational_status: OperationalStatusLiteral = "ready"


class RoomUpdate(BaseModel):
    type_id: uuid.UUID | None = None
    number: str | None = Field(default=None, min_length=1, max_length=20)
    operational_status: OperationalStatusLiteral | None = None
