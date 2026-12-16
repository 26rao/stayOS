from __future__ import annotations

import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import Date, case, cast, func, literal, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.analytics.models import AuditLog, Feedback, FeedbackToken
from app.modules.analytics.schemas import (
    AuditLogListResponse,
    AuditLogOut,
    BookingTrendPoint,
    DepartmentPerformance,
    FeedbackLinkOut,
    FeedbackListResponse,
    FeedbackOut,
    FeedbackSubmitOut,
    LowStockItemSummary,
    OwnerAnalyticsOut,
    PublicFeedbackContextOut,
)
from app.modules.billing.models import Payment
from app.modules.hotels.models import Hotel, Room
from app.modules.operations.models import StaffTask
from app.modules.orders.models import InventoryItem, Order
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay
from app.modules.stays.service import hash_guest_token

REVENUE_RECOGNITION_POLICY = (
    "Nightly accrual over non-cancelled bookings (confirmed, checked_in, "
    "checked_out) prorated to [start_date, end_date]; room revenue uses "
    "nightly_rate_snapshot and excludes F&B orders."
)


def record_audit_log(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID | None,
    actor_role: str,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    row = AuditLog(
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        metadata_json=metadata or {},
    )
    session.add(row)
    return row


def list_audit_logs(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    entity_type: str | None = None,
    action: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditLogListResponse:
    base_stmt = select(AuditLog).where(AuditLog.hotel_id == hotel_id)
    if entity_type:
        base_stmt = base_stmt.where(AuditLog.entity_type == entity_type)
    if action:
        base_stmt = base_stmt.where(AuditLog.action == action)

    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.scalars(
        base_stmt.order_by(AuditLog.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return AuditLogListResponse(
        items=[AuditLogOut.model_validate(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def create_feedback_token_row(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    ttl_hours: int = 168,
    now_utc: datetime | None = None,
) -> tuple[FeedbackToken, str]:
    """Create a scoped expiring FeedbackToken inside the current transaction."""
    current_now = now_utc or datetime.now(timezone.utc)
    raw_token = secrets.token_urlsafe(24)
    token_row = FeedbackToken(
        hotel_id=hotel_id,
        stay_id=stay_id,
        token_hash=hash_guest_token(raw_token),
        expires_at=current_now + timedelta(hours=ttl_hours),
    )
    session.add(token_row)
    session.flush()
    return token_row, raw_token


def issue_stay_feedback_link(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    ttl_hours: int = 168,
    now_utc: datetime | None = None,
) -> FeedbackLinkOut:
    stay = session.scalar(
        select(Stay).where(Stay.id == stay_id, Stay.hotel_id == hotel_id)
    )
    if stay is None:
        raise AppError(404, "not_found", "Stay not found")
    if stay.checked_out_at is None:
        raise AppError(
            409,
            "stay_not_checked_out",
            "Feedback link can only be issued after checkout",
        )

    existing_feedback = session.scalar(
        select(Feedback.id).where(Feedback.stay_id == stay.id)
    )
    if existing_feedback is not None:
        raise AppError(
            409,
            "feedback_already_submitted",
            "Feedback has already been submitted for this stay",
        )

    token_row, raw_token = create_feedback_token_row(
        session,
        hotel_id=hotel_id,
        stay_id=stay.id,
        ttl_hours=ttl_hours,
        now_utc=now_utc,
    )
    session.commit()
    return FeedbackLinkOut(
        stay_id=stay.id,
        expires_at=token_row.expires_at,
        feedback_token=raw_token,
        feedback_path=f"/feedback?token={raw_token}",
    )


def _validate_feedback_token(
    session: Session,
    *,
    raw_token: str,
    now_utc: datetime | None = None,
    lock: bool = False,
) -> tuple[FeedbackToken, Stay, Reservation, Room, Hotel]:
    clean = raw_token.strip()
    if not clean:
        raise AppError(401, "invalid_feedback_token", "Feedback token is required")

    token_hash = hash_guest_token(clean)
    stmt = select(FeedbackToken).where(FeedbackToken.token_hash == token_hash)
    if lock:
        stmt = stmt.with_for_update()
    token_row = session.scalar(stmt)
    if token_row is None:
        raise AppError(401, "invalid_feedback_token", "Invalid feedback token")

    current_now = now_utc or datetime.now(timezone.utc)
    if token_row.expires_at <= current_now:
        raise AppError(401, "expired_feedback_token", "Feedback link has expired")
    if token_row.used_at is not None:
        raise AppError(
            409,
            "feedback_already_submitted",
            "Feedback has already been submitted",
        )

    existing_fb = session.scalar(
        select(Feedback.id).where(Feedback.stay_id == token_row.stay_id)
    )
    if existing_fb is not None:
        raise AppError(
            409,
            "feedback_already_submitted",
            "Feedback has already been submitted",
        )

    bundle = session.execute(
        select(Stay, Reservation, Room, Hotel)
        .join(
            Reservation,
            (Reservation.id == Stay.reservation_id)
            & (Reservation.hotel_id == Stay.hotel_id),
        )
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
        .join(Hotel, Hotel.id == Stay.hotel_id)
        .where(Stay.id == token_row.stay_id, Stay.hotel_id == token_row.hotel_id)
    ).first()
    if bundle is None:
        raise AppError(404, "not_found", "Stay not found for feedback token")
    stay, reservation, room, hotel = bundle
    return token_row, stay, reservation, room, hotel


def get_public_feedback_context(
    session: Session,
    *,
    raw_token: str,
    now_utc: datetime | None = None,
) -> PublicFeedbackContextOut:
    token_row, _stay, reservation, room, hotel = _validate_feedback_token(
        session, raw_token=raw_token, now_utc=now_utc, lock=False
    )
    return PublicFeedbackContextOut(
        hotel_name=hotel.name,
        room_number=room.number,
        arrival_date=reservation.arrival_date,
        departure_date=reservation.departure_date,
        expires_at=token_row.expires_at,
    )


def submit_public_feedback(
    session: Session,
    *,
    raw_token: str,
    rating: int,
    comment: str | None = None,
    now_utc: datetime | None = None,
) -> FeedbackSubmitOut:
    current_now = now_utc or datetime.now(timezone.utc)
    token_row, stay, _reservation, _room, _hotel = _validate_feedback_token(
        session, raw_token=raw_token, now_utc=current_now, lock=True
    )
    clean_comment = (comment or "").strip() or None
    fb = Feedback(
        hotel_id=stay.hotel_id,
        stay_id=stay.id,
        rating=rating,
        comment=clean_comment,
    )
    token_row.used_at = current_now
    session.add(fb)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409,
            "feedback_already_submitted",
            "Feedback has already been submitted for this stay",
        ) from exc

    record_audit_log(
        session,
        hotel_id=stay.hotel_id,
        actor_auth_user_id=None,
        actor_role="guest",
        action="feedback.submitted",
        entity_type="feedback",
        entity_id=fb.id,
        metadata={"stay_id": str(stay.id), "rating": rating},
    )
    session.commit()
    session.refresh(fb)
    return FeedbackSubmitOut(
        id=fb.id,
        stay_id=fb.stay_id,
        rating=fb.rating,
        comment=fb.comment,
        created_at=fb.created_at,
    )


def list_hotel_feedback(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> FeedbackListResponse:
    agg = session.execute(
        select(
            func.count(Feedback.id).label("total"),
            func.avg(Feedback.rating).label("avg_rating"),
        ).where(Feedback.hotel_id == hotel_id)
    ).one()

    rows = session.execute(
        select(Feedback, Room.number, Guest.name)
        .join(
            Stay,
            (Stay.id == Feedback.stay_id) & (Stay.hotel_id == Feedback.hotel_id),
        )
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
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
        .where(Feedback.hotel_id == hotel_id)
        .order_by(Feedback.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()

    items = [
        FeedbackOut(
            id=fb.id,
            hotel_id=fb.hotel_id,
            stay_id=fb.stay_id,
            room_number=room_num,
            guest_name=guest_name,
            rating=fb.rating,
            comment=fb.comment,
            created_at=fb.created_at,
        )
        for fb, room_num, guest_name in rows
    ]
    avg_rating = (
        round(float(agg.avg_rating), 2) if agg.avg_rating is not None else None
    )
    return FeedbackListResponse(
        items=items,
        average_rating=avg_rating,
        total=int(agg.total or 0),
        limit=limit,
        offset=offset,
    )


def get_owner_analytics(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    start_date: date,
    end_date: date,
) -> OwnerAnalyticsOut:
    if end_date < start_date:
        raise AppError(
            400, "invalid_date_range", "end_date must be on or after start_date"
        )
    window_nights = (end_date - start_date).days + 1
    if window_nights > 3660:
        raise AppError(
            400,
            "date_range_too_large",
            "Date range cannot exceed 3660 days",
        )

    hotel = session.get(Hotel, hotel_id)
    if hotel is None:
        raise AppError(404, "not_found", "Hotel not found")

    window_end_excl = end_date + timedelta(days=1)
    tz = ZoneInfo(hotel.timezone)
    start_utc = datetime.combine(start_date, time.min, tzinfo=tz).astimezone(
        timezone.utc
    )
    end_excl_utc = datetime.combine(window_end_excl, time.min, tzinfo=tz).astimezone(
        timezone.utc
    )

    room_counts = session.execute(
        select(
            func.count(Room.id).label("total_rooms"),
            func.coalesce(
                func.sum(
                    case((Room.operational_status != "out_of_service", 1), else_=0)
                ),
                0,
            ).label("sellable_rooms"),
        ).where(Room.hotel_id == hotel_id)
    ).one()
    total_rooms = int(room_counts.total_rooms or 0)
    sellable_rooms = int(room_counts.sellable_rooms or 0)
    sellable_room_nights = sellable_rooms * window_nights

    overlap_days_expr = func.greatest(
        0,
        func.least(Reservation.departure_date, literal(window_end_excl))
        - func.greatest(Reservation.arrival_date, literal(start_date)),
    )
    res_agg = session.execute(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            Reservation.status.in_(
                                ("confirmed", "checked_in", "checked_out")
                            ),
                            overlap_days_expr,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("occupied_room_nights"),
            func.coalesce(
                func.sum(
                    case(
                        (
                            Reservation.status.in_(
                                ("confirmed", "checked_in", "checked_out")
                            ),
                            overlap_days_expr * Reservation.nightly_rate_snapshot,
                        ),
                        else_=0,
                    )
                ),
                0,
            ).label("room_revenue_paise"),
            func.coalesce(
                func.sum(
                    case((Reservation.status == "cancelled", 1), else_=0)
                ),
                0,
            ).label("cancelled_count"),
        ).where(
            Reservation.hotel_id == hotel_id,
            Reservation.arrival_date < window_end_excl,
            Reservation.departure_date > start_date,
        )
    ).one()

    occupied_room_nights = int(res_agg.occupied_room_nights or 0)
    sold_room_nights = occupied_room_nights
    room_revenue_paise = int(res_agg.room_revenue_paise or 0)
    cancelled_excluded = int(res_agg.cancelled_count or 0)

    occupancy_rate = (
        round(occupied_room_nights / sellable_room_nights, 4)
        if sellable_room_nights > 0
        else None
    )
    adr_paise = (
        round(room_revenue_paise / sold_room_nights, 2)
        if sold_room_nights > 0
        else None
    )
    revpar_paise = (
        round(room_revenue_paise / sellable_room_nights, 2)
        if sellable_room_nights > 0
        else None
    )

    room_service_revenue_paise = int(
        session.scalar(
            select(func.coalesce(func.sum(Order.total_paise), 0)).where(
                Order.hotel_id == hotel_id,
                Order.status == "delivered",
                Order.created_at >= start_utc,
                Order.created_at < end_excl_utc,
            )
        )
        or 0
    )

    collected_payments_paise = int(
        session.scalar(
            select(func.coalesce(func.sum(Payment.amount_paise), 0)).where(
                Payment.hotel_id == hotel_id,
                Payment.status == "captured",
                Payment.created_at >= start_utc,
                Payment.created_at < end_excl_utc,
            )
        )
        or 0
    )

    booking_day = cast(func.timezone(hotel.timezone, Reservation.created_at), Date)
    booking_trend = session.execute(
        select(
            booking_day.label("day"),
            func.count(Reservation.id).label("bookings"),
            func.count(Reservation.id).filter(Reservation.status == "cancelled").label("cancelled"),
        )
        .where(
            Reservation.hotel_id == hotel_id,
            Reservation.created_at >= start_utc,
            Reservation.created_at < end_excl_utc,
        )
        .group_by(booking_day)
        .order_by(booking_day)
    ).all()

    task_response_time = func.extract("epoch", StaffTask.accepted_at - StaffTask.created_at)
    tasks_in_window = (
        StaffTask.hotel_id == hotel_id,
        StaffTask.created_at >= start_utc,
        StaffTask.created_at < end_excl_utc,
    )

    task_agg = session.execute(
        select(
            func.count(StaffTask.id).label("total_tasks"),
            func.coalesce(
                func.sum(case((StaffTask.status == "completed", 1), else_=0)),
                0,
            ).label("completed_tasks"),
            func.avg(task_response_time).label("avg_response_seconds"),
            func.avg(
                case(
                    (
                        StaffTask.completed_at.is_not(None),
                        func.extract(
                            "epoch", StaffTask.completed_at - StaffTask.created_at
                        ),
                    ),
                    else_=None,
                )
            ).label("avg_completion_seconds"),
        ).where(*tasks_in_window)
    ).one()

    department_rows = session.execute(
        select(
            StaffTask.department,
            func.count(StaffTask.id).label("tasks"),
            func.count(StaffTask.id).filter(StaffTask.status == "completed").label("completed"),
            func.avg(task_response_time).label("avg_response_seconds"),
        )
        .where(*tasks_in_window)
        .group_by(StaffTask.department)
        .order_by(StaffTask.department)
    ).all()

    fb_agg = session.execute(
        select(
            func.count(Feedback.id).label("feedback_count"),
            func.avg(Feedback.rating).label("avg_rating"),
        ).where(
            Feedback.hotel_id == hotel_id,
            Feedback.created_at >= start_utc,
            Feedback.created_at < end_excl_utc,
        )
    ).one()

    low_stock_rows = session.scalars(
        select(InventoryItem)
        .where(
            InventoryItem.hotel_id == hotel_id,
            InventoryItem.quantity <= InventoryItem.reorder_threshold,
        )
        .order_by(InventoryItem.name.asc())
    ).all()

    return OwnerAnalyticsOut(
        hotel_id=hotel.id,
        currency=hotel.currency,
        start_date=start_date,
        end_date=end_date,
        window_nights=window_nights,
        revenue_recognition_policy=REVENUE_RECOGNITION_POLICY,
        total_rooms=total_rooms,
        sellable_rooms=sellable_rooms,
        sellable_room_nights=sellable_room_nights,
        occupied_room_nights=occupied_room_nights,
        sold_room_nights=sold_room_nights,
        cancelled_bookings_excluded=cancelled_excluded,
        room_revenue_paise=room_revenue_paise,
        room_service_revenue_paise=room_service_revenue_paise,
        collected_payments_paise=collected_payments_paise,
        occupancy_rate=occupancy_rate,
        adr_paise=adr_paise,
        revpar_paise=revpar_paise,
        total_tasks=int(task_agg.total_tasks or 0),
        completed_tasks=int(task_agg.completed_tasks or 0),
        avg_task_response_seconds=(
            round(float(task_agg.avg_response_seconds), 2)
            if task_agg.avg_response_seconds is not None
            else None
        ),
        avg_task_completion_seconds=(
            round(float(task_agg.avg_completion_seconds), 2)
            if task_agg.avg_completion_seconds is not None
            else None
        ),
        feedback_count=int(fb_agg.feedback_count or 0),
        average_rating=(
            round(float(fb_agg.avg_rating), 2)
            if fb_agg.avg_rating is not None
            else None
        ),
        low_stock_count=len(low_stock_rows),
        booking_trend=[BookingTrendPoint(date=row.day, bookings=row.bookings, cancelled=row.cancelled) for row in booking_trend],
        department_performance=[
            DepartmentPerformance(
                department=row.department,
                tasks=row.tasks,
                completed=row.completed,
                avg_response_seconds=(
                    round(float(row.avg_response_seconds), 2)
                    if row.avg_response_seconds is not None
                    else None
                ),
            )
            for row in department_rows
        ],
        low_stock_items=[
            LowStockItemSummary(
                id=item.id,
                name=item.name,
                unit=item.unit,
                quantity=item.quantity,
                reorder_threshold=item.reorder_threshold,
            )
            for item in low_stock_rows
        ],
    )
