from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class InventoryItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    name: str
    unit: str
    quantity: Decimal
    reorder_threshold: Decimal
    is_low_stock: bool
    created_at: datetime
    updated_at: datetime


class InventoryListResponse(BaseModel):
    items: list[InventoryItemOut]
    total: int
    limit: int
    offset: int


class InventoryItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    unit: str = Field(min_length=1, max_length=32)
    quantity: Decimal = Field(default=Decimal("0"), ge=0)
    reorder_threshold: Decimal = Field(default=Decimal("0"), ge=0)


class InventoryItemUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    reorder_threshold: Decimal | None = Field(default=None, ge=0)


class InventoryAdjustRequest(BaseModel):
    delta: Decimal
    reason: Literal["manual_adjustment", "restock"] = "manual_adjustment"
    note: str | None = Field(default=None, max_length=250)


class InventoryMovementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    item_id: uuid.UUID
    delta: Decimal
    reason: str
    source_id: uuid.UUID | None = None
    created_at: datetime


class InventoryMovementListResponse(BaseModel):
    items: list[InventoryMovementOut]
    total: int
    limit: int
    offset: int
