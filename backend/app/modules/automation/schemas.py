from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

NotificationChannelLiteral = Literal["in_app", "email"]
NotificationStatusLiteral = Literal["pending", "sent", "failed"]


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    channel: NotificationChannelLiteral
    recipient_ref: str
    template: str
    subject: str
    body: str
    status: NotificationStatusLiteral
    dedupe_key: str
    sent_at: datetime | None = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    items: list[NotificationOut]
    total: int
    limit: int
    offset: int


class FailedOutboxEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    event_type: str
    entity_id: uuid.UUID
    attempts: int
    last_error: str | None = None
    failed_at: datetime
    created_at: datetime


class FailedOutboxEventListResponse(BaseModel):
    items: list[FailedOutboxEventOut]
    total: int
    limit: int
    offset: int
