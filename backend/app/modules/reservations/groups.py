"""Atomic checkout for plans that reserve more than one room or room segment."""

from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.reservations.extra_beds import peak_beds, room_extra_bed_limit
from app.modules.reservations.models import BookingGroup, Guest, Reservation
from app.modules.reservations.schemas import BookingRoomSelection, GroupReservationCreate, GroupReservationOut
from app.modules.reservations.service import (
    _get_active_hotel_by_slug,
    _to_public_out,
    _validate_dates,
    blocking_reservations,
    hotel_rooms,
)


def _confirmation(session: Session, hotel: Hotel, group: BookingGroup) -> GroupReservationOut:
    rows = session.execute(
        select(Reservation, Room, RoomType)
        .join(Room, (Room.id == Reservation.room_id) & (Room.hotel_id == Reservation.hotel_id))
        .join(RoomType, (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id))
        .where(Reservation.hotel_id == hotel.id, Reservation.booking_group_id == group.id)
        .order_by(Reservation.arrival_date, Room.number, Reservation.id)
    ).all()
    rooms = [_to_public_out(reservation, hotel=hotel, room=room, room_type=category) for reservation, room, category in rows]
    return GroupReservationOut(
        id=group.id, booking_reference=group.booking_reference, hotel_name=hotel.name,
        arrival_date=group.arrival_date, departure_date=group.departure_date, guests=group.guests_count,
        currency=hotel.currency, rooms=rooms, total_paise=sum(room.estimated_total_paise for room in rooms),
    )


def _existing_group(session: Session, hotel: Hotel, key: str, request_hash: str) -> BookingGroup | None:
    group = session.scalar(select(BookingGroup).where(BookingGroup.hotel_id == hotel.id, BookingGroup.idempotency_key == key))
    if group is not None and group.request_hash != request_hash:
        raise AppError(409, "idempotency_conflict", "This booking key belongs to a different group request")
    return group


def _validate_allocation(payload: GroupReservationCreate, selections: list[BookingRoomSelection]) -> None:
    if all((leg.arrival_date, leg.departure_date) == (payload.arrival_date, payload.departure_date) for leg in selections):
        if sum(leg.guests for leg in selections) == payload.guests:
            return
    elif len(selections) == 2:
        first, second = selections
        if (
            first.arrival_date == payload.arrival_date
            and first.arrival_date < first.departure_date == second.arrival_date < second.departure_date
            and second.departure_date == payload.departure_date
            and first.guests == second.guests == payload.guests
        ):
            return
    raise AppError(400, "invalid_room_allocation", "Assign every guest for the full stay or use two contiguous segments with the entire party")


def create_group_reservation(
    session: Session, *, slug: str, payload: GroupReservationCreate, idempotency_key: str,
) -> tuple[GroupReservationOut, bool]:
    key = idempotency_key.strip()
    if not key or len(key) > 128:
        raise AppError(400, "invalid_idempotency_key", "A valid Idempotency-Key is required for a group reservation")

    name = payload.guest_name.strip()
    if not name:
        raise AppError(400, "invalid_guest", "Enter the name of the lead guest")
    email = (payload.guest_email or "").strip() or None
    phone = (payload.guest_phone or "").strip() or None
    selections = sorted(payload.rooms, key=lambda leg: (leg.arrival_date, leg.departure_date, leg.room_id))
    canonical = payload.model_dump(mode="json", exclude={"rooms", "guest_name", "guest_email", "guest_phone"})
    canonical.update(rooms=[leg.model_dump(mode="json") for leg in selections], guest_name=name, guest_email=email, guest_phone=phone)
    request_hash = hashlib.sha256(json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    hotel = _get_active_hotel_by_slug(session, slug)
    existing = _existing_group(session, hotel, key, request_hash)
    if existing is not None:
        return _confirmation(session, hotel, existing), True

    room_ids = {leg.room_id for leg in selections}
    if len(room_ids) != len(selections):
        raise AppError(400, "duplicate_room", "Each room can appear only once in a booking plan")
    _validate_allocation(payload, selections)

    bed_requests = [(leg.arrival_date, leg.departure_date, leg.extra_beds) for leg in selections if leg.extra_beds]
    if bed_requests:
        # Serialize shared bed inventory before acquiring any room locks.
        hotel = session.scalars(select(Hotel).where(Hotel.id == hotel.id).with_for_update().execution_options(populate_existing=True)).one()
    _validate_dates(payload.arrival_date, payload.departure_date, hotel.max_stay_nights)
    if payload.arrival_date < datetime.now(ZoneInfo(hotel.timezone)).date():
        raise AppError(400, "past_arrival", "Choose an arrival on or after today at the hotel")

    # Keep the same room lock used by single bookings, with a global order across groups.
    catalog = {room.id: (room, category) for room, category in session.execute(
        hotel_rooms(hotel.id).where(Room.id.in_(room_ids)).order_by(Room.id).with_for_update(of=Room)
        .execution_options(populate_existing=True)
    )}
    existing = _existing_group(session, hotel, key, request_hash)
    if existing is not None:
        return _confirmation(session, hotel, existing), True
    if set(catalog) != room_ids:
        raise AppError(404, "not_found", "One or more rooms were not found at this hotel")

    bookings = blocking_reservations(hotel.id, payload.arrival_date, payload.departure_date)
    blockers = list(session.execute(bookings.with_only_columns(
        Reservation.room_id, Reservation.arrival_date, Reservation.departure_date,
    ).where(Reservation.room_id.in_(room_ids))))
    total = 0
    rates = {}
    for leg in selections:
        room, category = catalog[leg.room_id]
        if room.operational_status == "out_of_service" or any(
            room.id == room_id and leg.arrival_date < end and leg.departure_date > start
            for room_id, start, end in blockers
        ):
            raise AppError(409, "room_unavailable", "A room in this option is no longer available. Search again for a new plan.")
        required_beds = max(0, leg.guests - category.capacity)
        if required_beds != leg.extra_beds or required_beds > room_extra_bed_limit(category):
            raise AppError(409, "capacity_exceeded", "A room can no longer accommodate its assigned guests")
        rate = category.nightly_rate_paise + leg.extra_beds * category.extra_bed_rate_paise
        rates[leg.room_id] = rate
        total += rate * (leg.departure_date - leg.arrival_date).days
    if bed_requests:
        existing_beds = [tuple(row) for row in session.execute(bookings.with_only_columns(
            Reservation.arrival_date, Reservation.departure_date, Reservation.extra_beds,
        ).where(Reservation.extra_beds > 0))]
        if peak_beds([*existing_beds, *bed_requests], payload.arrival_date, payload.departure_date) > hotel.extra_bed_stock:
            raise AppError(409, "extra_beds_unavailable", "The shared extra beds are no longer available for these nights")
    if total != payload.expected_total_paise:
        raise AppError(409, "price_changed", "The price changed. Search again to review the current total.")

    group = BookingGroup(
        hotel_id=hotel.id, booking_reference=f"STG-{secrets.token_hex(8).upper()}",
        idempotency_key=key, request_hash=request_hash, arrival_date=payload.arrival_date,
        departure_date=payload.departure_date, guests_count=payload.guests,
    )
    guest = Guest(hotel_id=hotel.id, name=name, email=email, phone=phone)
    try:
        session.add_all([group, guest])
        session.flush()
        reservations = [Reservation(
            hotel_id=hotel.id, booking_group_id=group.id, guest_id=guest.id, room_id=leg.room_id,
            arrival_date=leg.arrival_date, departure_date=leg.departure_date, guests_count=leg.guests,
            status="confirmed", nightly_rate_snapshot=rates[leg.room_id], extra_beds=leg.extra_beds,
            extra_bed_rate_snapshot=catalog[leg.room_id][1].extra_bed_rate_paise if leg.extra_beds else 0,
            booking_reference=f"STY-{secrets.token_hex(8).upper()}",
        ) for leg in selections]
        session.add_all(reservations)
        session.flush()
        for reservation in reservations:
            enqueue_outbox_event(session, hotel_id=hotel.id, event_type="reservation.created", entity_id=reservation.id, version=1)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        existing = _existing_group(session, hotel, key, request_hash)
        if existing is not None:
            return _confirmation(session, hotel, existing), True
        code = "room_unavailable" if getattr(exc.orig, "sqlstate", None) == "23P01" else "conflict"
        raise AppError(409, code, "The group booking could not be completed. Search again before retrying.") from exc

    dispatch_inline_if_enabled(session)
    return _confirmation(session, hotel, group), False
