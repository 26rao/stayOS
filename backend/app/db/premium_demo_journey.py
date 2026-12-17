"""Plan one ready desk arrival for the fictional property without refreshing history."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.premium_demo_seed import check_database_identity, check_target, find_demo
from app.db.session import get_session_factory
from app.modules.hotels.models import Hotel, Room
from app.modules.reservations.models import Reservation
from app.modules.reservations.schemas import PublicReservationCreate
from app.modules.reservations.service import create_public_reservation, get_public_availability
from app.modules.stays.service import occupied_room


def journey_key(day: date) -> str:
    return f"banyan-courtyard-demo:desk-journey:{day.isoformat()}"


def plan_journey(session: Session, hotel: Hotel, day: date, room_number: str | None = None) -> dict:
    departure = day + timedelta(days=1)
    summary = {"hotel_local_date": day.isoformat(), "departure_if_created": departure.isoformat()}
    match = session.execute(
        select(Reservation.status, Room.number)
        .join(Room, (Room.id == Reservation.room_id) & (Room.hotel_id == Reservation.hotel_id))
        .where(Reservation.hotel_id == hotel.id, Reservation.idempotency_key == journey_key(day))
    ).one_or_none()
    if match is not None:
        return {**summary, "action": "already_seeded", "room": match.number, "status": match.status, "new_reservations": 0}

    due = session.execute(
        select(Room.number, Room.operational_status, occupied_room(Room.id, Room.hotel_id))
        .join(Reservation, (Reservation.room_id == Room.id) & (Reservation.hotel_id == Room.hotel_id))
        .where(Room.hotel_id == hotel.id, Reservation.status == "confirmed", Reservation.arrival_date == day)
        .order_by(Room.number)
    ).all()
    eligible = [number for number, status, occupied in due if status == "ready" and not occupied]
    if eligible:
        return {**summary, "action": "use_existing_arrival", "ready_arrival_rooms": eligible, "new_reservations": 0}

    availability = get_public_availability(session, slug=hotel.slug, arrival_date=day, departure_date=departure, guests=1)
    ready_rooms = set(session.scalars(select(Room.id).where(
        Room.hotel_id == hotel.id, Room.operational_status == "ready", ~occupied_room(Room.id, Room.hotel_id)
    )))
    candidates = [room for room in availability.available_rooms if room.room_id in ready_rooms]
    if room_number:
        candidates = [room for room in candidates if room.room_number == room_number]
    offer = min(candidates, key=lambda room: (room.room_number != "203", room.nightly_rate_paise, room.room_number), default=None)
    blocked = [
        {"room": number, "rejection": "room_occupied" if occupied else "room_not_ready", "room_status": status}
        for number, status, occupied in due
    ]
    if offer is None:
        return {**summary, "action": "no_ready_room", "blocked_arrivals": blocked, "new_reservations": 0}
    return {
        **summary, "action": "create_arrival", "blocked_arrivals": blocked,
        "room": offer.room_number, "room_id": offer.room_id,
        "rate_paise": offer.nightly_rate_paise, "new_guests": 1, "new_reservations": 1,
    }


def apply_journey(session: Session, hotel: Hotel, day: date, room_number: str) -> dict:
    # Lock the approved room before checking readiness and taking a reservation.
    session.scalar(select(Room.id).where(
        Room.hotel_id == hotel.id, Room.number == room_number
    ).with_for_update())
    plan = plan_journey(session, hotel, day, room_number)
    if plan["action"] == "no_ready_room":
        raise ValueError("The approved room is no longer ready and available. Generate a new dry run.")
    if plan["action"] != "create_arrival":
        return plan

    reservation, replayed = create_public_reservation(
        session, slug=hotel.slug, idempotency_key=journey_key(day),
        payload=PublicReservationCreate(
            room_id=plan["room_id"], arrival_date=day, departure_date=day + timedelta(days=1),
            guests=1, guest_name="Banyan Reception Walkthrough (Demo)",
        ),
    )
    return {
        "action": "already_seeded" if replayed else "created_arrival",
        "room": reservation.room_number,
        "arrival": reservation.arrival_date.isoformat(),
        "departure": reservation.departure_date.isoformat(),
        "new_reservations": int(not replayed),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Create the approved same-day synthetic arrival if needed")
    parser.add_argument("--as-of", type=date.fromisoformat, help="Hotel-local date from the approved dry run")
    parser.add_argument("--room", help="Room number from the approved dry run")
    args = parser.parse_args()
    if args.apply and not (args.as_of and args.room):
        parser.error("--apply requires --as-of and --room from the approved dry run")
    try:
        settings = get_settings()
        if args.apply:
            check_target(settings)
        else:
            check_database_identity(settings)
        with get_session_factory()() as session:
            if not args.apply:
                session.execute(text("SET TRANSACTION READ ONLY"))
            hotel = find_demo(session, lock=args.apply)
            today = datetime.now(ZoneInfo(hotel.timezone)).date()
            if args.apply and args.as_of != today:
                raise ValueError("The approved date has changed. Generate a new hotel-local dry run.")
            day = args.as_of or today
            if args.apply:
                result = apply_journey(session, hotel, day, args.room)
            else:
                result = plan_journey(session, hotel, day, args.room)
                result.pop("room_id", None)
        print(json.dumps(result, indent=2))
    except (ValueError, AppError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
