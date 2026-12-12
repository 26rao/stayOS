from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OrderStatusLiteral = Literal[
    "placed", "accepted", "preparing", "ready", "delivered", "cancelled"
]


class MenuItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    name: str
    price_paise: int
    available: bool


class MenuListResponse(BaseModel):
    items: list[MenuItemOut]
    total: int
    limit: int
    offset: int


class OrderItemRequest(BaseModel):
    menu_item_id: uuid.UUID
    quantity: int = Field(ge=1, le=50)


class GuestOrderCreate(BaseModel):
    items: list[OrderItemRequest] = Field(min_length=1, max_length=30)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class OrderItemOut(BaseModel):
    id: uuid.UUID
    menu_item_id: uuid.UUID
    menu_item_name: str
    quantity: int
    unit_price_snapshot: int
    line_total_paise: int


class OrderOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    stay_id: uuid.UUID
    room_number: str
    guest_name: str
    status: OrderStatusLiteral
    total_paise: int
    items: list[OrderItemOut]
    created_at: datetime
    updated_at: datetime


class OrderListResponse(BaseModel):
    items: list[OrderOut]
    total: int
    limit: int
    offset: int


class OrderTransitionRequest(BaseModel):
    target_status: Literal[
        "accepted", "preparing", "ready", "delivered", "cancelled"
    ]
