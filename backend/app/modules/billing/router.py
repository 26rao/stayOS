from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.billing.schemas import (
    CheckOutOut,
    CheckOutRequest,
    InvoiceOut,
    RazorpayTestOrderOut,
    RecordPaymentRequest,
)
from app.modules.billing.service import (
    check_out_stay,
    create_razorpay_test_order,
    finalize_stay_invoice,
    get_stay_invoice,
    record_invoice_payment,
    verify_and_process_razorpay_webhook,
)
from app.modules.stays.dependencies import get_current_guest
from app.modules.stays.schemas import GuestMeOut

router = APIRouter(tags=["billing"])


@router.get("/guest/invoice", response_model=InvoiceOut)
def get_my_invoice(
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return get_stay_invoice(db, hotel_id=guest.hotel_id, stay_id=guest.stay_id)


@router.get("/hotels/{hotel_id}/stays/{stay_id}/invoice", response_model=InvoiceOut)
def get_hotel_stay_invoice(
    stay_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return get_stay_invoice(db, hotel_id=ctx.hotel_id, stay_id=stay_id)


@router.post(
    "/hotels/{hotel_id}/stays/{stay_id}/finalize-invoice",
    response_model=InvoiceOut,
)
def post_finalize_invoice(
    stay_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return finalize_stay_invoice(db, hotel_id=ctx.hotel_id, stay_id=stay_id)


@router.post(
    "/hotels/{hotel_id}/invoices/{invoice_id}/record-payment",
    response_model=InvoiceOut,
)
def post_record_payment(
    invoice_id: uuid.UUID,
    payload: RecordPaymentRequest,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> InvoiceOut:
    return record_invoice_payment(
        db, hotel_id=ctx.hotel_id, invoice_id=invoice_id, payload=payload
    )


@router.post(
    "/hotels/{hotel_id}/stays/{stay_id}/check-out",
    response_model=CheckOutOut,
)
def post_check_out(
    stay_id: uuid.UUID,
    payload: CheckOutRequest | None = None,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> CheckOutOut:
    req = payload or CheckOutRequest()
    return check_out_stay(
        db,
        hotel_id=ctx.hotel_id,
        stay_id=stay_id,
        actor_role=ctx.role,
        actor_auth_user_id=ctx.user.user_id,
        settlement_override=req.settlement_override,
        override_reason=req.override_reason,
    )


@router.post(
    "/hotels/{hotel_id}/invoices/{invoice_id}/razorpay-order",
    response_model=RazorpayTestOrderOut,
)
def post_create_razorpay_test_order(
    invoice_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> RazorpayTestOrderOut:
    return create_razorpay_test_order(
        db, hotel_id=ctx.hotel_id, invoice_id=invoice_id
    )


@router.post("/webhooks/razorpay")
async def post_razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None),
    x_razorpay_event_id: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    raw_body = await request.body()
    settings = get_settings()
    return verify_and_process_razorpay_webhook(
        db,
        raw_body=raw_body,
        signature=x_razorpay_signature,
        event_id_header=x_razorpay_event_id,
        webhook_secret=settings.razorpay_webhook_secret,
    )
