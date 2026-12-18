"""Owner-scoped booking policy updates, serialized with shared bed bookings."""

import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.hotels.schemas import HotelBookingPolicy, RoomExtraBedPolicy
from app.modules.reservations.extra_beds import peak_beds
from app.modules.reservations.models import Reservation
from app.modules.reservations.service import blocking_reservations


def update_booking_policy(session: Session, hotel_id: uuid.UUID, policy: HotelBookingPolicy) -> Hotel:
    hotel = session.scalars(select(Hotel).where(Hotel.id == hotel_id).with_for_update()).one()
    today = datetime.now(ZoneInfo(hotel.timezone)).date()
    holds = [tuple(row) for row in session.execute(blocking_reservations(hotel.id, today, date.max)
        .with_only_columns(Reservation.arrival_date, Reservation.departure_date, Reservation.extra_beds)
        .where(Reservation.extra_beds > 0))]
    if peak_beds(holds, today, date.max) > policy.extra_bed_stock:
        raise AppError(409, "extra_beds_already_reserved", "The stock limit would be lower than existing extra-bed commitments")
    hotel.extra_bed_stock = policy.extra_bed_stock
    hotel.max_stay_nights = policy.max_stay_nights
    session.commit()
    return hotel


def update_room_extra_bed_policy(
    session: Session, hotel_id: uuid.UUID, category_id: uuid.UUID, policy: RoomExtraBedPolicy,
) -> RoomType:
    hotel = session.scalars(select(Hotel).where(Hotel.id == hotel_id).with_for_update()).one()
    kind = session.scalar(select(RoomType).where(RoomType.hotel_id == hotel_id, RoomType.id == category_id))
    if kind is None:
        raise AppError(404, "not_found", "Room category not found")
    maximum = policy.maximum_occupancy
    if (maximum is None and policy.extra_bed_limit) or (maximum is not None and maximum < kind.capacity):
        raise AppError(400, "invalid_bed_policy", "Maximum occupancy must be explicit for extra beds and cannot be below standard occupancy")
    limit = min(policy.extra_bed_limit, (maximum or kind.capacity) - kind.capacity)
    today = datetime.now(ZoneInfo(hotel.timezone)).date()
    invalidated = session.scalar(
        blocking_reservations(hotel_id, today, date.max).with_only_columns(Reservation.id)
        .join(Room, (Room.id == Reservation.room_id) & (Room.hotel_id == Reservation.hotel_id))
        .where(Room.type_id == kind.id, Reservation.extra_beds > limit).limit(1)
    )
    if invalidated is not None:
        raise AppError(409, "extra_beds_already_reserved", "This policy would invalidate an existing extra-bed reservation")
    kind.maximum_occupancy = maximum
    kind.extra_bed_limit = policy.extra_bed_limit
    kind.extra_bed_rate_paise = policy.extra_bed_rate_paise
    session.commit()
    return kind
