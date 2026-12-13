from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.analytics.service import (
    create_feedback_token_row,
    record_audit_log,
)
from app.modules.billing.models import Invoice, InvoiceLine, Payment
from app.modules.billing.schemas import (
    CheckOutOut,
    InvoiceLineOut,
    InvoiceOut,
    PaymentOut,
    RazorpayTestOrderOut,
    RecordPaymentRequest,
)
from app.modules.hotels.models import Hotel, Room
from app.modules.operations.models import StaffTask
from app.modules.operations.service import select_assignee_membership_id
from app.modules.orders.models import Order
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay


def _load_stay_bundle(
    session: Session, *, hotel_id: uuid.UUID, stay_id: uuid.UUID, lock: bool = False
) -> tuple[Stay, Reservation, Guest, Room, Hotel]:
    stmt = (
        select(Stay, Reservation, Guest, Room, Hotel)
        .join(
            Reservation,
            (Reservation.id == Stay.reservation_id)
            & (Reservation.hotel_id == Stay.hotel_id),
        )
        .join(
            Guest,
            (Guest.id == Reservation.guest_id)
            & (Guest.hotel_id == Reservation.hotel_id),
        )
        .join(
            Room,
            (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id),
        )
        .join(Hotel, Hotel.id == Stay.hotel_id)
        .where(Stay.id == stay_id, Stay.hotel_id == hotel_id)
    )
    if lock:
        stmt = stmt.with_for_update(of=Stay)
    row = session.execute(stmt).first()
    if row is None:
        raise AppError(404, "not_found", "Stay not found")
    return row  # type: ignore[return-value]


def _get_or_create_invoice(
    session: Session, *, hotel_id: uuid.UUID, stay_id: uuid.UUID, lock: bool = False
) -> Invoice:
    stmt = select(Invoice).where(
        Invoice.stay_id == stay_id, Invoice.hotel_id == hotel_id
    )
    if lock:
        stmt = stmt.with_for_update()
    invoice = session.scalar(stmt)
    if invoice is None:
        session.execute(
            pg_insert(Invoice)
            .values(
                id=uuid.uuid4(),
                hotel_id=hotel_id,
                stay_id=stay_id,
                status="draft",
                total_paise=0,
            )
            .on_conflict_do_nothing(index_elements=["stay_id"])
        )
        stmt2 = select(Invoice).where(
            Invoice.stay_id == stay_id, Invoice.hotel_id == hotel_id
        )
        if lock:
            stmt2 = stmt2.with_for_update()
        invoice = session.scalar(stmt2)
        assert invoice is not None
    return invoice


def _sync_draft_invoice_lines(
    session: Session,
    *,
    invoice: Invoice,
    stay: Stay,
    reservation: Reservation,
    room: Room,
) -> None:
    if invoice.status != "draft":
        return

    nights = (reservation.departure_date - reservation.arrival_date).days
    room_amount = nights * reservation.nightly_rate_snapshot
    room_desc = f"Room {room.number} ({nights} night{'s' if nights != 1 else ''})"

    candidates: list[dict[str, object]] = [
        {
            "id": uuid.uuid4(),
            "hotel_id": invoice.hotel_id,
            "invoice_id": invoice.id,
            "source_type": "room_night",
            "source_id": reservation.id,
            "description": room_desc,
            "amount_paise": room_amount,
        }
    ]

    delivered_orders = session.scalars(
        select(Order)
        .where(
            Order.hotel_id == invoice.hotel_id,
            Order.stay_id == stay.id,
            Order.status == "delivered",
        )
        .order_by(Order.created_at.asc())
    ).all()
    for order in delivered_orders:
        candidates.append(
            {
                "id": uuid.uuid4(),
                "hotel_id": invoice.hotel_id,
                "invoice_id": invoice.id,
                "source_type": "order",
                "source_id": order.id,
                "description": f"Room service order ({str(order.id)[:8]})",
                "amount_paise": order.total_paise,
            }
        )

    session.execute(
        pg_insert(InvoiceLine)
        .values(candidates)
        .on_conflict_do_nothing(
            index_elements=["invoice_id", "source_type", "source_id"]
        )
    )
    total = (
        session.scalar(
            select(func.coalesce(func.sum(InvoiceLine.amount_paise), 0)).where(
                InvoiceLine.invoice_id == invoice.id
            )
        )
        or 0
    )
    invoice.total_paise = int(total)


def _hydrate_invoice(
    session: Session,
    *,
    invoice: Invoice,
    guest: Guest,
    room: Room,
    reservation: Reservation,
    hotel: Hotel,
) -> InvoiceOut:
    lines = session.scalars(
        select(InvoiceLine)
        .where(
            InvoiceLine.invoice_id == invoice.id,
            InvoiceLine.hotel_id == invoice.hotel_id,
        )
        .order_by(InvoiceLine.created_at.asc(), InvoiceLine.id.asc())
    ).all()
    payments = session.scalars(
        select(Payment)
        .where(
            Payment.invoice_id == invoice.id,
            Payment.hotel_id == invoice.hotel_id,
        )
        .order_by(Payment.created_at.asc())
    ).all()
    paid_paise = sum(p.amount_paise for p in payments if p.status == "captured")
    balance = max(0, invoice.total_paise - paid_paise)
    return InvoiceOut(
        id=invoice.id,
        hotel_id=invoice.hotel_id,
        stay_id=invoice.stay_id,
        guest_name=guest.name,
        room_number=room.number,
        booking_reference=reservation.booking_reference,
        currency=hotel.currency,
        status=invoice.status,  # type: ignore[arg-type]
        total_paise=invoice.total_paise,
        paid_paise=paid_paise,
        balance_due_paise=balance,
        finalized_at=invoice.finalized_at,
        lines=[InvoiceLineOut.model_validate(line) for line in lines],
        payments=[PaymentOut.model_validate(p) for p in payments],
        created_at=invoice.created_at,
        updated_at=invoice.updated_at,
    )


def get_stay_invoice(
    session: Session, *, hotel_id: uuid.UUID, stay_id: uuid.UUID
) -> InvoiceOut:
    stay, reservation, guest, room, hotel = _load_stay_bundle(
        session, hotel_id=hotel_id, stay_id=stay_id
    )
    invoice = _get_or_create_invoice(session, hotel_id=hotel_id, stay_id=stay.id)
    if invoice.status == "draft":
        _sync_draft_invoice_lines(
            session,
            invoice=invoice,
            stay=stay,
            reservation=reservation,
            room=room,
        )
    session.commit()
    session.refresh(invoice)
    return _hydrate_invoice(
        session,
        invoice=invoice,
        guest=guest,
        room=room,
        reservation=reservation,
        hotel=hotel,
    )


def finalize_stay_invoice(
    session: Session, *, hotel_id: uuid.UUID, stay_id: uuid.UUID
) -> InvoiceOut:
    stay, reservation, guest, room, hotel = _load_stay_bundle(
        session, hotel_id=hotel_id, stay_id=stay_id, lock=True
    )
    invoice = _get_or_create_invoice(
        session, hotel_id=hotel_id, stay_id=stay.id, lock=True
    )
    if invoice.status != "draft":
        raise AppError(
            409,
            "invalid_transition",
            f"Invoice is already '{invoice.status}' and cannot be re-finalized",
        )

    _sync_draft_invoice_lines(
        session,
        invoice=invoice,
        stay=stay,
        reservation=reservation,
        room=room,
    )
    invoice.status = "finalized"
    invoice.finalized_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(invoice)
    return _hydrate_invoice(
        session,
        invoice=invoice,
        guest=guest,
        room=room,
        reservation=reservation,
        hotel=hotel,
    )


def record_invoice_payment(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    invoice_id: uuid.UUID,
    payload: RecordPaymentRequest,
) -> InvoiceOut:
    invoice = session.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.hotel_id == hotel_id)
        .with_for_update()
    )
    if invoice is None:
        raise AppError(404, "not_found", "Invoice not found")

    if invoice.status == "draft":
        raise AppError(
            409,
            "invoice_not_finalized",
            "Finalize the invoice before recording a payment",
        )
    if invoice.status == "paid":
        raise AppError(409, "invoice_already_paid", "Invoice is already paid")

    ref = payload.provider_reference.strip()
    if not ref:
        raise AppError(
            400, "invalid_reference", "provider_reference cannot be blank"
        )

    existing_ref = session.scalar(
        select(Payment.id).where(Payment.provider_reference == ref)
    )
    if existing_ref is not None:
        raise AppError(
            409,
            "duplicate_payment",
            f"Payment reference '{ref}' has already been recorded",
        )

    captured_sum = (
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.hotel_id == hotel_id,
                Payment.status == "captured",
            )
        )
        or 0
    )
    if int(captured_sum) + payload.amount_paise > invoice.total_paise:
        raise AppError(
            400,
            "overpayment_not_allowed",
            "Payment exceeds remaining invoice balance",
        )

    stay, reservation, guest, room, hotel = _load_stay_bundle(
        session, hotel_id=hotel_id, stay_id=invoice.stay_id
    )
    payment = Payment(
        hotel_id=hotel_id,
        invoice_id=invoice.id,
        provider=payload.provider,
        provider_reference=ref,
        amount_paise=payload.amount_paise,
        currency=hotel.currency,
        status="captured",
    )
    session.add(payment)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409,
            "duplicate_payment",
            f"Payment reference '{ref}' has already been recorded",
        ) from exc

    if int(captured_sum) + payload.amount_paise == invoice.total_paise:
        invoice.status = "paid"

    session.commit()
    session.refresh(invoice)
    return _hydrate_invoice(
        session,
        invoice=invoice,
        guest=guest,
        room=room,
        reservation=reservation,
        hotel=hotel,
    )


def check_out_stay(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    actor_role: str,
    actor_auth_user_id: uuid.UUID | None = None,
    settlement_override: bool = False,
    override_reason: str | None = None,
) -> CheckOutOut:
    stay, reservation, _guest, room, _hotel = _load_stay_bundle(
        session, hotel_id=hotel_id, stay_id=stay_id, lock=True
    )
    if stay.checked_out_at is not None or reservation.status != "checked_in":
        raise AppError(
            409,
            "invalid_transition",
            f"Stay cannot check out from reservation status '{reservation.status}'",
        )

    invoice = session.scalar(
        select(Invoice)
        .where(Invoice.stay_id == stay.id, Invoice.hotel_id == hotel_id)
        .with_for_update()
    )
    if invoice is None or invoice.status == "draft":
        raise AppError(
            409,
            "invoice_not_finalized",
            "Invoice must be finalized before check-out",
        )

    captured_sum = (
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.hotel_id == hotel_id,
                Payment.status == "captured",
            )
        )
        or 0
    )
    is_settled = int(captured_sum) >= invoice.total_paise or invoice.status == "paid"
    if not is_settled:
        if not settlement_override:
            raise AppError(
                409,
                "unpaid_invoice",
                "Invoice has unpaid balance; record payment or provide owner override",
            )
        if actor_role != "owner":
            raise AppError(
                403,
                "forbidden",
                "Only hotel owners can authorize unpaid checkout override",
            )
        if not (override_reason or "").strip():
            raise AppError(
                400,
                "override_reason_required",
                "override_reason is required when overriding unpaid settlement",
            )

    now_utc = datetime.now(timezone.utc)
    stay.checked_out_at = now_utc
    reservation.status = "checked_out"

    # Revoke all active guest sessions for this stay atomically.
    revoke_result = session.execute(
        update(GuestSession)
        .where(
            GuestSession.hotel_id == hotel_id,
            GuestSession.stay_id == stay.id,
            GuestSession.revoked_at.is_(None),
        )
        .values(revoked_at=now_utc)
    )
    sessions_revoked = int(revoke_result.rowcount or 0)

    # Mark room dirty unless already out_of_service, and schedule checkout cleaning task.
    locked_room = session.scalar(
        select(Room)
        .where(Room.id == room.id, Room.hotel_id == hotel_id)
        .with_for_update()
    )
    assert locked_room is not None
    if locked_room.operational_status != "out_of_service":
        locked_room.operational_status = "dirty"

    assignee_id = select_assignee_membership_id(
        session, hotel_id=hotel_id, department="housekeeping"
    )
    cleaning_task = StaffTask(
        hotel_id=hotel_id,
        request_id=None,
        room_id=locked_room.id,
        assigned_membership_id=assignee_id,
        department="housekeeping",
        title=f"Checkout cleaning: Room {locked_room.number}",
        status="assigned" if assignee_id is not None else "pending",
        due_at=now_utc + timedelta(minutes=60),
    )
    session.add(cleaning_task)
    session.flush()

    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="reservation.checked_out",
        entity_id=reservation.id,
        stay_id=stay.id,
    )
    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="task.created",
        entity_id=cleaning_task.id,
        version=1,
    )

    if settlement_override and not is_settled:
        record_audit_log(
            session,
            hotel_id=hotel_id,
            actor_auth_user_id=actor_auth_user_id,
            actor_role=actor_role,
            action="billing.checkout_override",
            entity_type="stay",
            entity_id=stay.id,
            metadata={
                "invoice_id": str(invoice.id),
                "total_paise": invoice.total_paise,
                "captured_paise": int(captured_sum),
                "override_reason": (override_reason or "").strip(),
            },
        )

    _fb_row, raw_feedback_token = create_feedback_token_row(
        session,
        hotel_id=hotel_id,
        stay_id=stay.id,
        now_utc=now_utc,
    )

    session.commit()
    dispatch_inline_if_enabled(session)

    return CheckOutOut(
        stay_id=stay.id,
        reservation_id=reservation.id,
        room_id=locked_room.id,
        room_number=locked_room.number,
        checked_out_at=now_utc,
        sessions_revoked=sessions_revoked,
        cleaning_task_id=cleaning_task.id,
        invoice_status=invoice.status,  # type: ignore[arg-type]
        feedback_token=raw_feedback_token,
    )


def create_razorpay_test_order(
    session: Session, *, hotel_id: uuid.UUID, invoice_id: uuid.UUID
) -> RazorpayTestOrderOut:
    invoice = session.scalar(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.hotel_id == hotel_id)
        .with_for_update()
    )
    if invoice is None:
        raise AppError(404, "not_found", "Invoice not found")
    if invoice.status != "finalized":
        raise AppError(
            409,
            "invalid_transition",
            "Razorpay test order requires a finalized unpaid invoice",
        )

    captured_sum = (
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.hotel_id == hotel_id,
                Payment.status == "captured",
            )
        )
        or 0
    )
    balance = invoice.total_paise - int(captured_sum)
    if balance <= 0:
        raise AppError(409, "invoice_already_paid", "Invoice has no balance due")

    hotel = session.get(Hotel, hotel_id)
    assert hotel is not None
    order_id = f"order_test_{secrets.token_hex(8)}"
    payment = Payment(
        hotel_id=hotel_id,
        invoice_id=invoice.id,
        provider="razorpay",
        provider_reference=f"rzp_pending_{secrets.token_hex(8)}",
        provider_order_id=order_id,
        amount_paise=balance,
        currency=hotel.currency,
        status="pending",
    )
    session.add(payment)
    session.commit()
    session.refresh(payment)
    return RazorpayTestOrderOut(
        payment_id=payment.id,
        invoice_id=invoice.id,
        provider_order_id=order_id,
        amount_paise=payment.amount_paise,
        currency=payment.currency,
        status=payment.status,
    )


def verify_and_process_razorpay_webhook(
    session: Session,
    *,
    raw_body: bytes,
    signature: str | None,
    event_id_header: str | None,
    webhook_secret: str,
) -> dict[str, str]:
    if not webhook_secret:
        raise AppError(400, "webhook_not_configured", "Webhook secret not configured")
    if not signature:
        raise AppError(401, "invalid_signature", "Missing Razorpay webhook signature")

    expected = hmac.new(
        webhook_secret.encode("utf-8"), raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, signature.strip()):
        raise AppError(401, "invalid_signature", "Invalid Razorpay webhook signature")

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AppError(400, "invalid_payload", "Malformed webhook JSON") from exc

    event_id = (event_id_header or str(payload.get("event_id") or "")).strip()
    if not event_id:
        raise AppError(400, "missing_event_id", "Webhook event ID is required")

    already = session.scalar(
        select(Payment.id).where(
            Payment.provider == "razorpay",
            Payment.provider_event_id == event_id,
        )
    )
    if already is not None:
        return {"status": "duplicate_ignored"}

    payment_entity = (
        payload.get("payload", {}).get("payment", {}).get("entity", {})
    )
    order_id = str(payment_entity.get("order_id") or "").strip()
    payment_ref = str(payment_entity.get("id") or "").strip()
    amount = payment_entity.get("amount")
    currency = str(payment_entity.get("currency") or "").strip().upper()

    if not order_id or not payment_ref or not isinstance(amount, int):
        raise AppError(400, "invalid_payload", "Missing payment entity fields")

    payment = session.scalar(
        select(Payment)
        .where(
            Payment.provider == "razorpay",
            Payment.provider_order_id == order_id,
        )
        .with_for_update()
    )
    if payment is None:
        raise AppError(404, "not_found", "Matching Razorpay order not found")

    if amount != payment.amount_paise or currency != payment.currency:
        raise AppError(
            400,
            "payment_mismatch",
            "Webhook amount or currency does not match expected order",
        )

    invoice = session.scalar(
        select(Invoice)
        .where(
            Invoice.id == payment.invoice_id,
            Invoice.hotel_id == payment.hotel_id,
        )
        .with_for_update()
    )
    assert invoice is not None

    payment.status = "captured"
    payment.provider_reference = payment_ref
    payment.provider_event_id = event_id
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return {"status": "duplicate_ignored"}

    captured_sum = (
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.invoice_id == invoice.id,
                Payment.hotel_id == invoice.hotel_id,
                Payment.status == "captured",
            )
        )
        or 0
    )
    if int(captured_sum) >= invoice.total_paise and invoice.status == "finalized":
        invoice.status = "paid"

    session.commit()
    return {"status": "processed"}
