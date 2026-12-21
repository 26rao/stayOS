from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import Date, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.reservations.models import BLOCKING_RESERVATION_STATUSES, BookingGroup, Guest, Reservation
from app.modules.stays.models import Stay
from app.modules.stays.schemas import CheckInEligibility
from app.modules.stays.service import assess_check_in, occupied_room
from app.modules.reservations.schemas import (
    PublicAvailabilityResponse,
    PublicAvailableRoom,
    PublicReservationCreate,
    PublicReservationOut,
    ReservationListResponse,
    ReservationOut,
)


def _validate_dates(arrival_date: date, departure_date: date, max_nights: int | None = None) -> int:
    if departure_date <= arrival_date:
        raise AppError(
            400, "invalid_dates", "departure_date must be after arrival_date"
        )
    nights = (departure_date - arrival_date).days
    if max_nights is not None and nights > max_nights:
        raise AppError(400, "stay_too_long", f"This property accepts stays of up to {max_nights} nights")
    return nights


def _get_active_hotel_by_slug(session: Session, slug: str) -> Hotel:
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == slug, Hotel.active.is_(True))
    )
    if hotel is None:
        raise AppError(404, "not_found", "Hotel not found")
    return hotel


def _validate_public_booking_dates(hotel: Hotel, arrival: date, departure: date) -> tuple[int, date]:
    nights = _validate_dates(arrival, departure, hotel.max_stay_nights)
    today = datetime.now(ZoneInfo(hotel.timezone)).date()
    if arrival < today:
        raise AppError(400, "past_arrival", "Choose an arrival on or after today at the hotel")
    return nights, today


def hotel_rooms(hotel_id: uuid.UUID):
    return select(Room, RoomType).join(
        RoomType, (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id)
    ).where(Room.hotel_id == hotel_id)


def blocking_reservations(hotel_id: uuid.UUID, arrival: date, departure: date):
    return select(Reservation).where(
        Reservation.hotel_id == hotel_id,
        Reservation.status.in_(BLOCKING_RESERVATION_STATUSES),
        func.daterange(Reservation.arrival_date, Reservation.departure_date, "[)").op("&&")(
            func.daterange(arrival, departure, "[)")
        ),
    )


def _canonical_reservation_hash(
    *,
    slug: str,
    payload: PublicReservationCreate,
    guest_name: str,
    guest_email: str | None,
    guest_phone: str | None,
) -> str:
    canonical = {
        "slug": slug,
        "room_id": str(payload.room_id),
        "arrival_date": payload.arrival_date.isoformat(),
        "departure_date": payload.departure_date.isoformat(),
        "guests": payload.guests,
        "guest_name": guest_name,
        "guest_email": guest_email,
        "guest_phone": guest_phone,
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def _to_public_out(
    reservation: Reservation,
    *,
    hotel: Hotel,
    room: Room,
    room_type: RoomType,
) -> PublicReservationOut:
    nights = (reservation.departure_date - reservation.arrival_date).days
    return PublicReservationOut(
        id=reservation.id,
        hotel_id=hotel.id,
        hotel_name=hotel.name,
        hotel_slug=hotel.slug,
        room_id=room.id,
        room_number=room.number,
        room_type_name=room_type.name,
        arrival_date=reservation.arrival_date,
        departure_date=reservation.departure_date,
        guests_count=reservation.guests_count,
        status=reservation.status,  # type: ignore[arg-type]
        nightly_rate_snapshot=reservation.nightly_rate_snapshot,
        extra_beds=reservation.extra_beds,
        extra_bed_rate_snapshot=reservation.extra_bed_rate_snapshot,
        nights=nights,
        estimated_total_paise=nights * reservation.nightly_rate_snapshot,
        booking_reference=reservation.booking_reference,
        created_at=reservation.created_at,
    )


def _to_staff_out(
    reservation: Reservation,
    *,
    guest: Guest,
    room: Room,
    room_type: RoomType,
    stay_id: uuid.UUID | None = None,
    check_in_eligibility: CheckInEligibility | None = None,
    group_booking_reference: str | None = None,
) -> ReservationOut:
    nights = (reservation.departure_date - reservation.arrival_date).days
    return ReservationOut(
        id=reservation.id,
        hotel_id=reservation.hotel_id,
        guest_id=guest.id,
        guest_name=guest.name,
        guest_email=guest.email,
        guest_phone=guest.phone,
        room_id=room.id,
        room_number=room.number,
        room_type_name=room_type.name,
        arrival_date=reservation.arrival_date,
        departure_date=reservation.departure_date,
        guests_count=reservation.guests_count,
        status=reservation.status,  # type: ignore[arg-type]
        nightly_rate_snapshot=reservation.nightly_rate_snapshot,
        nights=nights,
        estimated_total_paise=nights * reservation.nightly_rate_snapshot,
        booking_reference=reservation.booking_reference,
        group_booking_reference=group_booking_reference,
        stay_id=stay_id,
        check_in_eligibility=check_in_eligibility,
        created_at=reservation.created_at,
        updated_at=reservation.updated_at,
    )


def get_public_availability(
    session: Session,
    *,
    slug: str,
    arrival_date: date,
    departure_date: date,
    guests: int,
) -> PublicAvailabilityResponse:
    if guests < 1:
        raise AppError(400, "invalid_guests", "guests must be at least 1")
    hotel = _get_active_hotel_by_slug(session, slug)
    nights, _ = _validate_public_booking_dates(hotel, arrival_date, departure_date)

    overlapping_room_ids = blocking_reservations(hotel.id, arrival_date, departure_date).with_only_columns(Reservation.room_id)

    rows = session.execute(
        hotel_rooms(hotel.id)
        .where(
            Room.hotel_id == hotel.id,
            Room.operational_status != "out_of_service",
            RoomType.capacity >= guests,
            Room.id.notin_(overlapping_room_ids),
        )
        .order_by(RoomType.nightly_rate_paise.asc(), Room.number.asc())
    ).all()

    available_rooms = [
        PublicAvailableRoom(
            room_id=room.id,
            room_number=room.number,
            room_type_id=rt.id,
            room_type_name=rt.name,
            capacity=rt.capacity,
            nightly_rate_paise=rt.nightly_rate_paise,
            nights=nights,
            estimated_total_paise=nights * rt.nightly_rate_paise,
        )
        for room, rt in rows
    ]

    return PublicAvailabilityResponse(
        hotel_id=hotel.id,
        hotel_name=hotel.name,
        hotel_slug=hotel.slug,
        currency=hotel.currency,
        timezone=hotel.timezone,
        arrival_date=arrival_date,
        departure_date=departure_date,
        guests=guests,
        nights=nights,
        available_rooms=available_rooms,
    )


def _load_public_reservation_by_idempotency(
    session: Session, *, hotel: Hotel, idem_key: str, request_hash: str
) -> PublicReservationOut | None:
    existing = session.scalar(
        select(Reservation).where(
            Reservation.hotel_id == hotel.id,
            Reservation.idempotency_key == idem_key,
        )
    )
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise AppError(
            409,
            "idempotency_conflict",
            "Idempotency key was already used with a different booking payload",
        )
    row = session.execute(
        select(Room, RoomType)
        .join(
            RoomType,
            (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id),
        )
        .where(Room.id == existing.room_id, Room.hotel_id == hotel.id)
    ).one()
    room, rt = row
    return _to_public_out(existing, hotel=hotel, room=room, room_type=rt)


def create_public_reservation(
    session: Session,
    *,
    slug: str,
    payload: PublicReservationCreate,
    idempotency_key: str | None = None,
) -> tuple[PublicReservationOut, bool]:
    """Create a public reservation atomically; returns (reservation, was_replayed)."""
    _validate_dates(payload.arrival_date, payload.departure_date)
    guest_name = payload.guest_name.strip()
    if not guest_name:
        raise AppError(400, "invalid_guest", "guest_name cannot be blank")
    guest_email = payload.guest_email.strip() if payload.guest_email else None
    guest_phone = payload.guest_phone.strip() if payload.guest_phone else None

    hotel = _get_active_hotel_by_slug(session, slug)

    raw_idem = idempotency_key if idempotency_key is not None else payload.idempotency_key
    idem_key = raw_idem.strip() if raw_idem and raw_idem.strip() else None
    req_hash = _canonical_reservation_hash(
        slug=hotel.slug,
        payload=payload,
        guest_name=guest_name,
        guest_email=guest_email,
        guest_phone=guest_phone,
    )

    if idem_key is not None:
        replayed = _load_public_reservation_by_idempotency(
            session, hotel=hotel, idem_key=idem_key, request_hash=req_hash
        )
        if replayed is not None:
            return replayed, True

    _validate_public_booking_dates(hotel, payload.arrival_date, payload.departure_date)
    room_row = session.execute(
        select(Room, RoomType)
        .join(
            RoomType,
            (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id),
        )
        .where(Room.id == payload.room_id, Room.hotel_id == hotel.id)
        .with_for_update(of=Room)
    ).first()
    if room_row is None:
        raise AppError(404, "not_found", "Room not found for this hotel")
    room, room_type = room_row

    # A request waiting for this room may have missed the original committed booking.
    if idem_key is not None:
        replayed = _load_public_reservation_by_idempotency(
            session, hotel=hotel, idem_key=idem_key, request_hash=req_hash
        )
        if replayed is not None:
            return replayed, True

    if room.operational_status == "out_of_service":
        raise AppError(
            409, "room_unavailable", "Selected room is currently out of service"
        )
    if room_type.capacity < payload.guests:
        raise AppError(
            400,
            "capacity_exceeded",
            f"Room capacity ({room_type.capacity}) is below requested guests ({payload.guests})",
        )

    overlap_exists = session.scalar(
        blocking_reservations(hotel.id, payload.arrival_date, payload.departure_date)
        .with_only_columns(Reservation.id).where(Reservation.room_id == room.id)
    )
    if overlap_exists is not None:
        raise AppError(
            409,
            "room_unavailable",
            "Selected room is not available for the requested dates",
        )

    guest = Guest(
        hotel_id=hotel.id,
        name=guest_name,
        email=guest_email,
        phone=guest_phone,
    )
    session.add(guest)
    session.flush()

    reservation = Reservation(
        hotel_id=hotel.id,
        guest_id=guest.id,
        room_id=room.id,
        arrival_date=payload.arrival_date,
        departure_date=payload.departure_date,
        guests_count=payload.guests,
        status="confirmed",
        nightly_rate_snapshot=room_type.nightly_rate_paise,
        booking_reference=f"STY-{secrets.token_hex(4).upper()}",
        idempotency_key=idem_key,
        request_hash=req_hash if idem_key is not None else None,
    )
    session.add(reservation)

    try:
        session.flush()
        enqueue_outbox_event(
            session,
            hotel_id=hotel.id,
            event_type="reservation.created",
            entity_id=reservation.id,
            version=1,
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if idem_key is not None:
            replayed = _load_public_reservation_by_idempotency(
                session, hotel=hotel, idem_key=idem_key, request_hash=req_hash
            )
            if replayed is not None:
                return replayed, True

        err_text = str(exc.orig).lower() if exc.orig else str(exc).lower()
        if "ex_reservations_no_overlap" in err_text or "exclusion" in err_text:
            raise AppError(
                409,
                "room_unavailable",
                "Selected room is not available for the requested dates",
            ) from exc
        raise AppError(
            409, "conflict", "Could not complete reservation due to conflict"
        ) from exc

    dispatch_inline_if_enabled(session)
    session.refresh(reservation)
    return _to_public_out(reservation, hotel=hotel, room=room, room_type=room_type), False


def list_hotel_reservations(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    from_date: date | None = None,
    to_date: date | None = None,
    status_filter: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> ReservationListResponse:
    base_stmt = (
        select(
            Reservation, Guest, Room, RoomType, Stay.id,
            func.timezone(Hotel.timezone, func.now()).cast(Date),
            occupied_room(Room.id, Room.hotel_id),
            BookingGroup.booking_reference,
        )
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
        .join(
            RoomType,
            (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id),
        )
        .outerjoin(
            Stay,
            (Stay.reservation_id == Reservation.id)
            & (Stay.hotel_id == Reservation.hotel_id),
        )
        .join(Hotel, Hotel.id == Reservation.hotel_id)
        .outerjoin(BookingGroup, (BookingGroup.id == Reservation.booking_group_id) & (BookingGroup.hotel_id == Reservation.hotel_id))
        .where(Reservation.hotel_id == hotel_id)
    )
    if from_date is not None:
        base_stmt = base_stmt.where(Reservation.departure_date > from_date)
    if to_date is not None:
        base_stmt = base_stmt.where(Reservation.arrival_date < to_date)
    if status_filter is not None:
        base_stmt = base_stmt.where(Reservation.status == status_filter)

    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.execute(
        base_stmt.order_by(
            Reservation.arrival_date.asc(), Reservation.created_at.asc()
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return ReservationListResponse(
        items=[
            _to_staff_out(
                res, guest=guest, room=room, room_type=rt, stay_id=stay_id,
                check_in_eligibility=assess_check_in(res, room, today, occupied=occupied),
                group_booking_reference=group_reference,
            )
            for res, guest, room, rt, stay_id, today, occupied, group_reference in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def cancel_hotel_reservation(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    reservation_id: uuid.UUID,
) -> ReservationOut:
    row = session.execute(
        select(Reservation, Guest, Room, RoomType)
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
        .join(
            RoomType,
            (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id),
        )
        .where(
            Reservation.id == reservation_id,
            Reservation.hotel_id == hotel_id,
        )
        .with_for_update(of=Reservation)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Reservation not found")

    reservation, guest, room, rt = row
    if reservation.status != "confirmed":
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot cancel reservation in '{reservation.status}' status",
        )

    reservation.status = "cancelled"
    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="reservation.cancelled",
        entity_id=reservation.id,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(reservation)
    return _to_staff_out(reservation, guest=guest, room=room, room_type=rt)
