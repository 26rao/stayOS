from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.modules.automation.email_adapter import DevEmailAdapter, EmailAdapter
from app.modules.automation.models import Notification
from app.modules.automation.schemas import (
    FailedOutboxEventListResponse,
    FailedOutboxEventOut,
    NotificationListResponse,
    NotificationOut,
)
from app.modules.hotels.models import Hotel, Room
from app.modules.operations.models import StaffTask
from app.modules.orders.models import InventoryItem
from app.modules.realtime.models import OutboxEvent
from app.modules.reservations.models import Guest, Reservation

_DEFAULT_EMAIL_ADAPTER = DevEmailAdapter()


def dispatch_notification(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    channel: str,
    recipient_ref: str,
    template: str,
    subject: str,
    body: str,
    dedupe_key: str,
    email_adapter: EmailAdapter | None = None,
    now_utc: datetime | None = None,
) -> tuple[Notification, bool]:
    """Create and send a notification idempotently by unique dedupe_key.

    Returns (notification, newly_sent).
    """
    current_now = now_utc or datetime.now(timezone.utc)
    stmt = (
        pg_insert(Notification)
        .values(
            id=uuid.uuid4(),
            hotel_id=hotel_id,
            channel=channel,
            recipient_ref=recipient_ref,
            template=template,
            subject=subject,
            body=body,
            status="pending",
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=["dedupe_key"])
    )
    session.execute(stmt)
    notif = session.scalar(
        select(Notification).where(Notification.dedupe_key == dedupe_key)
    )
    assert notif is not None

    if notif.status == "sent":
        return notif, False

    if channel == "email":
        adapter = email_adapter or _DEFAULT_EMAIL_ADAPTER
        adapter.send_email(recipient=recipient_ref, subject=subject, body=body)

    notif.status = "sent"
    notif.sent_at = current_now
    session.flush()
    return notif, True


def handle_outbox_automation(
    session: Session,
    event: OutboxEvent,
    *,
    email_adapter: EmailAdapter | None = None,
) -> None:
    """Execute idempotent automation workflows triggered by committed outbox events."""
    if event.event_type != "reservation.created":
        return

    row = session.execute(
        select(Reservation, Guest, Room, Hotel)
        .join(
            Guest,
            (Guest.id == Reservation.guest_id)
            & (Guest.hotel_id == Reservation.hotel_id),
        )
        .join(
            Room,
            (Room.id == Reservation.room_id)
            & (Room.hotel_id == Reservation.hotel_id),
        )
        .join(Hotel, Hotel.id == Reservation.hotel_id)
        .where(
            Reservation.id == event.entity_id,
            Reservation.hotel_id == event.hotel_id,
        )
    ).first()
    if row is None:
        return

    reservation, guest, room, hotel = row
    subject = f"Booking confirmed: {reservation.booking_reference} at {hotel.name}"
    body = (
        f"Hello {guest.name}, your stay in Room {room.number} "
        f"({reservation.arrival_date.isoformat()} to {reservation.departure_date.isoformat()}) "
        f"is confirmed. Reference: {reservation.booking_reference}."
    )

    dispatch_notification(
        session,
        hotel_id=hotel.id,
        channel="in_app",
        recipient_ref=f"hotel:{hotel.id}:frontdesk",
        template="booking_confirmation",
        subject=subject,
        body=body,
        dedupe_key=f"booking_confirm:{hotel.id}:{reservation.id}:in_app",
        email_adapter=email_adapter,
    )

    if guest.email:
        dispatch_notification(
            session,
            hotel_id=hotel.id,
            channel="email",
            recipient_ref=guest.email,
            template="booking_confirmation",
            subject=subject,
            body=body,
            dedupe_key=f"booking_confirm:{hotel.id}:{reservation.id}:email",
            email_adapter=email_adapter,
        )


def run_task_overdue_escalations(
    session: Session, *, now_utc: datetime | None = None
) -> int:
    """Flag overdue open tasks with escalated_at and emit deduped in-app alerts."""
    current_now = now_utc or datetime.now(timezone.utc)
    rows = session.execute(
        select(StaffTask, Room.number)
        .join(
            Room,
            (Room.id == StaffTask.room_id) & (Room.hotel_id == StaffTask.hotel_id),
        )
        .where(
            StaffTask.status != "completed",
            StaffTask.escalated_at.is_(None),
            StaffTask.due_at <= current_now,
        )
        .with_for_update(of=StaffTask, skip_locked=True)
    ).all()

    escalated = 0
    for task, room_number in rows:
        task.escalated_at = current_now
        _, sent = dispatch_notification(
            session,
            hotel_id=task.hotel_id,
            channel="in_app",
            recipient_ref=f"hotel:{task.hotel_id}:{task.department}",
            template="task_overdue_escalation",
            subject=f"Overdue {task.department} task for Room {room_number}",
            body=f"Task '{task.title}' passed due time ({task.due_at.isoformat()}).",
            dedupe_key=f"task_overdue:{task.hotel_id}:{task.id}",
            now_utc=current_now,
        )
        if sent:
            escalated += 1

    session.commit()
    return escalated


def run_low_stock_alerts(
    session: Session, *, now_utc: datetime | None = None
) -> int:
    """Emit daily deduped low-stock alerts for items at or below reorder_threshold."""
    current_now = now_utc or datetime.now(timezone.utc)
    rows = session.execute(
        select(InventoryItem, Hotel.timezone)
        .join(Hotel, Hotel.id == InventoryItem.hotel_id)
        .where(
            Hotel.active.is_(True),
            InventoryItem.quantity <= InventoryItem.reorder_threshold,
        )
    ).all()

    sent_count = 0
    for item, tz_name in rows:
        local_day = current_now.astimezone(ZoneInfo(tz_name)).date().isoformat()
        _, sent = dispatch_notification(
            session,
            hotel_id=item.hotel_id,
            channel="in_app",
            recipient_ref=f"hotel:{item.hotel_id}:owner",
            template="low_stock_alert",
            subject=f"Low stock alert: {item.name}",
            body=(
                f"{item.name} is at {item.quantity} {item.unit} "
                f"(threshold: {item.reorder_threshold} {item.unit})."
            ),
            dedupe_key=f"low_stock:{item.hotel_id}:{item.id}:{local_day}",
            now_utc=current_now,
        )
        if sent:
            sent_count += 1

    session.commit()
    return sent_count


def run_arrival_reminders(
    session: Session,
    *,
    now_utc: datetime | None = None,
    email_adapter: EmailAdapter | None = None,
) -> int:
    """Send reminders for confirmed reservations arriving tomorrow in hotel-local time."""
    current_now = now_utc or datetime.now(timezone.utc)
    hotels = session.scalars(select(Hotel).where(Hotel.active.is_(True))).all()

    sent_count = 0
    for hotel in hotels:
        tomorrow_local = current_now.astimezone(ZoneInfo(hotel.timezone)).date() + timedelta(
            days=1
        )
        rows = session.execute(
            select(Reservation, Guest, Room)
            .join(
                Guest,
                (Guest.id == Reservation.guest_id)
                & (Guest.hotel_id == Reservation.hotel_id),
            )
            .join(
                Room,
                (Room.id == Reservation.room_id)
                & (Room.hotel_id == Reservation.hotel_id),
            )
            .where(
                Reservation.hotel_id == hotel.id,
                Reservation.status == "confirmed",
                Reservation.arrival_date == tomorrow_local,
            )
        ).all()

        for res, guest, room in rows:
            subject = f"Arrival reminder: {hotel.name} tomorrow ({res.arrival_date.isoformat()})"
            body = (
                f"Hello {guest.name}, we look forward to welcoming you to Room {room.number} "
                f"tomorrow. Booking reference: {res.booking_reference}."
            )
            _, sent_app = dispatch_notification(
                session,
                hotel_id=hotel.id,
                channel="in_app",
                recipient_ref=f"hotel:{hotel.id}:frontdesk",
                template="arrival_reminder",
                subject=subject,
                body=body,
                dedupe_key=f"arrival_reminder:{hotel.id}:{res.id}:{res.arrival_date.isoformat()}:in_app",
                email_adapter=email_adapter,
                now_utc=current_now,
            )
            if sent_app:
                sent_count += 1

            if guest.email:
                _, sent_email = dispatch_notification(
                    session,
                    hotel_id=hotel.id,
                    channel="email",
                    recipient_ref=guest.email,
                    template="arrival_reminder",
                    subject=subject,
                    body=body,
                    dedupe_key=f"arrival_reminder:{hotel.id}:{res.id}:{res.arrival_date.isoformat()}:email",
                    email_adapter=email_adapter,
                    now_utc=current_now,
                )
                if sent_email:
                    sent_count += 1

    session.commit()
    return sent_count


def list_hotel_notifications(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    channel: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> NotificationListResponse:
    base_stmt = select(Notification).where(Notification.hotel_id == hotel_id)
    if channel is not None:
        base_stmt = base_stmt.where(Notification.channel == channel)
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.scalars(
        base_stmt.order_by(Notification.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return NotificationListResponse(
        items=[NotificationOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def list_failed_outbox_events(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> FailedOutboxEventListResponse:
    base_stmt = select(OutboxEvent).where(
        OutboxEvent.hotel_id == hotel_id,
        OutboxEvent.failed_at.is_not(None),
    )
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.scalars(
        base_stmt.order_by(OutboxEvent.failed_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return FailedOutboxEventListResponse(
        items=[FailedOutboxEventOut.model_validate(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
