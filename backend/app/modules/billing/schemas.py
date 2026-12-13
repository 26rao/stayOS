from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

InvoiceStatusLiteral = Literal["draft", "finalized", "paid"]
PaymentProviderLiteral = Literal["manual_demo", "razorpay"]


class InvoiceLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_type: str
    source_id: uuid.UUID
    description: str
    amount_paise: int


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: PaymentProviderLiteral
    provider_reference: str
    provider_order_id: str | None = None
    amount_paise: int
    currency: str
    status: str
    created_at: datetime


class InvoiceOut(BaseModel):
    id: uuid.UUID
    hotel_id: uuid.UUID
    stay_id: uuid.UUID
    guest_name: str
    room_number: str
    booking_reference: str
    currency: str
    status: InvoiceStatusLiteral
    total_paise: int
    paid_paise: int
    balance_due_paise: int
    finalized_at: datetime | None = None
    lines: list[InvoiceLineOut]
    payments: list[PaymentOut]
    created_at: datetime
    updated_at: datetime


class RecordPaymentRequest(BaseModel):
    amount_paise: int = Field(gt=0)
    provider: Literal["manual_demo"] = "manual_demo"
    provider_reference: str = Field(min_length=1, max_length=128)


class CheckOutRequest(BaseModel):
    settlement_override: bool = False
    override_reason: str | None = Field(default=None, max_length=250)


class CheckOutOut(BaseModel):
    stay_id: uuid.UUID
    reservation_id: uuid.UUID
    room_id: uuid.UUID
    room_number: str
    checked_out_at: datetime
    sessions_revoked: int
    cleaning_task_id: uuid.UUID
    invoice_status: InvoiceStatusLiteral
    feedback_token: str | None = None


class RazorpayTestOrderOut(BaseModel):
    payment_id: uuid.UUID
    invoice_id: uuid.UUID
    provider_order_id: str
    amount_paise: int
    currency: str
    status: str
