"""Find bounded, deterministically priced alternatives from hotel inventory."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.modules.hotels.models import Room, RoomType
from app.modules.reservations.extra_beds import BedHold, peak_beds, room_extra_bed_limit
from app.modules.reservations.models import Reservation
from app.modules.reservations.schemas import BookingOptions, BookingPlan, BookingRoomQuote
from app.modules.reservations.service import _get_active_hotel_by_slug, _validate_dates, blocking_reservations, hotel_rooms


@dataclass
class StayInventory:
    catalog: list[tuple[Room, RoomType]]
    busy: dict[uuid.UUID, list[tuple[date, date]]]
    bed_holds: list[BedHold]
    bed_stock: int

    def available(self, arrival: date, departure: date) -> list[BookingRoomQuote]:
        nights = (departure - arrival).days
        return [
            BookingRoomQuote(
                room_id=room.id, room_number=room.number, room_type_name=kind.name, capacity=kind.capacity,
                arrival_date=arrival, departure_date=departure, guests=1,
                nightly_rate_paise=kind.nightly_rate_paise, total_paise=nights * kind.nightly_rate_paise,
            )
            for room, kind in self.catalog
            if all(arrival >= end or departure <= start for start, end in self.busy.get(room.id, ()))
        ]

    def extra_bed_rooms(self, rooms: list[BookingRoomQuote], guests: int, arrival: date, departure: date) -> list[BookingRoomQuote]:
        free = self.free_beds(arrival, departure)
        if free <= 0:
            return []
        kinds = {room.id: kind for room, kind in self.catalog}
        choices = []
        for room in rooms:
            count = guests - room.capacity
            kind = kinds[room.room_id]
            if not 0 < count <= min(free, room_extra_bed_limit(kind)):
                continue
            choices.append(_quote_occupancy(room, guests, kind.extra_bed_rate_paise))
        return choices

    def free_beds(self, arrival: date, departure: date) -> int:
        return max(0, self.bed_stock - peak_beds(self.bed_holds, arrival, departure))


def _quote_occupancy(room: BookingRoomQuote, guests: int, bed_rate: int) -> BookingRoomQuote:
    beds = max(0, guests - room.capacity)
    rate = room.nightly_rate_paise + beds * bed_rate
    return room.model_copy(update={
        "guests": guests, "capacity": room.capacity + beds, "extra_beds": beds,
        "extra_bed_nightly_rate_paise": bed_rate if beds else 0, "nightly_rate_paise": rate,
        "total_paise": rate * (room.departure_date - room.arrival_date).days,
    })


def load_inventory(session: Session, hotel_id: uuid.UUID, start: date, end: date, bed_stock: int) -> StayInventory:
    catalog = list(session.execute(
        hotel_rooms(hotel_id).where(Room.operational_status != "out_of_service").order_by(Room.id)
    ).all())
    busy = defaultdict(list)
    holds = []
    rows = session.execute(blocking_reservations(hotel_id, start, end).with_only_columns(
        Reservation.room_id, Reservation.arrival_date, Reservation.departure_date, Reservation.extra_beds,
    ))
    for room_id, arrival, departure, beds in rows:
        busy[room_id].append((arrival, departure))
        if beds:
            holds.append((arrival, departure, beds))
    return StayInventory(catalog, busy, holds, bed_stock)


def _rank(rooms: tuple[BookingRoomQuote, ...], guests: int):
    return (sum(room.total_paise for room in rooms), len(rooms), sum(room.capacity for room in rooms) - guests, tuple(room.room_id for room in rooms))


def _group_candidates(rooms: list[BookingRoomQuote], guests: int) -> list[tuple[BookingRoomQuote, ...]]:
    # For each room count and reachable capacity, retain only the best candidate.
    states: dict[tuple[int, int], tuple[BookingRoomQuote, ...]] = {(0, 0): ()}
    for room in sorted(rooms, key=lambda item: item.room_id):
        for (count, capacity), chosen in list(states.items()):
            if capacity >= guests or count >= guests:
                continue
            key = (count + 1, min(guests, capacity + room.capacity))
            candidate = (*chosen, room)
            if key not in states or _rank(candidate, guests) < _rank(states[key], guests):
                states[key] = candidate
    return [chosen for (count, capacity), chosen in states.items() if capacity == guests and count > 1]


def _allocate(rooms: tuple[BookingRoomQuote, ...], guests: int) -> list[BookingRoomQuote]:
    assigned = []
    for index, room in enumerate(rooms):
        count = min(room.capacity, guests - (len(rooms) - index - 1))
        assigned.append(room.model_copy(update={"guests": count}))
        guests -= count
    return assigned


def _bed_group_candidates(inventory: StayInventory, rooms: list[BookingRoomQuote], guests: int) -> list[tuple[BookingRoomQuote, ...]]:
    if len(rooms) < 2 or guests < 2:
        return []
    free = min(guests, inventory.free_beds(rooms[0].arrival_date, rooms[0].departure_date))
    kinds = {room.id: kind for room, kind in inventory.catalog}
    if free == 0 or not any(room_extra_bed_limit(kinds[room.room_id]) for room in rooms):
        return []

    # Each state represents guests actually assigned and shared beds actually claimed.
    states: dict[tuple[int, int, int], tuple[BookingRoomQuote, ...]] = {(0, 0, 0): ()}
    for room in sorted(rooms, key=lambda offer: offer.room_id):
        kind = kinds[room.room_id]
        max_guests = min(guests, room.capacity + min(free, room_extra_bed_limit(kind)))
        offers = [_quote_occupancy(room, assigned, kind.extra_bed_rate_paise) for assigned in range(1, max_guests + 1)]
        for (count, assigned, beds), chosen in list(states.items()):
            if assigned == guests:
                continue
            for offer in offers[:guests - assigned]:
                if beds + offer.extra_beds > free:
                    continue
                key = (count + 1, assigned + offer.guests, beds + offer.extra_beds)
                candidate = (*chosen, offer)
                if key not in states or _rank(candidate, guests) < _rank(states[key], guests):
                    states[key] = candidate
    return [plan for (count, assigned, beds), plan in states.items() if count > 1 and assigned == guests and beds]


def _group_allocations(inventory: StayInventory, rooms: list[BookingRoomQuote], guests: int) -> list[tuple[BookingRoomQuote, ...]]:
    standard = [tuple(_allocate(plan, guests)) for plan in _group_candidates(rooms, guests)]
    return standard + _bed_group_candidates(inventory, rooms, guests)


def group_options(inventory: StayInventory, rooms: list[BookingRoomQuote], guests: int, arrival: date, departure: date) -> list[BookingPlan]:
    candidates = _group_allocations(inventory, rooms, guests)
    if not candidates:
        return []
    cheapest = min(candidates, key=lambda candidate: _rank(candidate, guests))
    convenient = min(candidates, key=lambda candidate: (len(candidate), _rank(candidate, guests)))
    choices = [("cheapest", cheapest)]
    if convenient != cheapest:
        choices.append(("fewest_rooms", convenient))
    return [BookingPlan(
        kind="group", priority=priority, arrival_date=arrival, departure_date=departure,
        rooms=list(selected), total_paise=sum(room.total_paise for room in selected),
    ) for priority, selected in choices]


def _flexible_options(inventory: StayInventory, *, arrival: date, nights: int, guests: int, first: date, last: date) -> list[BookingPlan]:
    ordinal = arrival.toordinal()
    nearby = sorted(
        (day for day in range(first.toordinal(), last.toordinal() + 1) if day != ordinal),
        key=lambda day: (abs(day - ordinal), day),
    )
    options = []
    for day in nearby:
        start = date.fromordinal(day)
        end = start + timedelta(days=nights)
        open_rooms = inventory.available(start, end)
        candidates = [(room.model_copy(update={"guests": guests}),) for room in open_rooms if room.capacity >= guests]
        candidates.extend((room,) for room in inventory.extra_bed_rooms(open_rooms, guests, start, end))
        candidates.extend(_group_allocations(inventory, open_rooms, guests))
        if candidates:
            rooms = min(candidates, key=lambda candidate: _rank(candidate, guests))
            options.append(BookingPlan(
                kind="flexible", priority="closest_dates", arrival_date=start, departure_date=end,
                rooms=list(rooms), total_paise=sum(room.total_paise for room in rooms),
            ))
            if len(options) == 3:
                break
    return options


def _whole_party_rooms(inventory: StayInventory, guests: int, start: date, end: date) -> list[BookingRoomQuote]:
    available = inventory.available(start, end)
    standard = [room.model_copy(update={"guests": guests}) for room in available if room.capacity >= guests]
    return standard + inventory.extra_bed_rooms(available, guests, start, end)


def _split_option(inventory: StayInventory, *, arrival: date, departure: date, guests: int) -> BookingPlan | None:
    best = None
    for day in range(arrival.toordinal() + 1, departure.toordinal()):
        transfer = date.fromordinal(day)
        # Two rooms per side suffice: only pairing the same physical room is forbidden.
        rank = lambda room: _rank((room,), guests)
        first = sorted(_whole_party_rooms(inventory, guests, arrival, transfer), key=rank)[:2]
        second = sorted(_whole_party_rooms(inventory, guests, transfer, departure), key=rank)[:2]
        for early in first:
            for late in second:
                if early.room_id == late.room_id:
                    continue
                pair = (early, late)
                if best is None or _rank(pair, guests) < _rank(best, guests):
                    best = pair
    if best is None:
        return None
    return BookingPlan(
        kind="split", priority="single_transfer", arrival_date=arrival, departure_date=departure,
        rooms=list(best), total_paise=sum(room.total_paise for room in best),
    )


def get_booking_options(session: Session, *, slug: str, arrival: date, departure: date, guests: int) -> BookingOptions:
    if not 1 <= guests <= 20:
        raise AppError(400, "invalid_guests", "Enter between 1 and 20 guests")
    hotel = _get_active_hotel_by_slug(session, slug)
    nights = _validate_dates(arrival, departure, hotel.max_stay_nights)
    today = datetime.now(ZoneInfo(hotel.timezone)).date()
    if arrival < today:
        raise AppError(400, "past_arrival", "Choose an arrival on or after today at the hotel")
    window = get_settings().booking_flexible_days
    first = date.fromordinal(max(today.toordinal(), arrival.toordinal() - window))
    last = date.fromordinal(min(date.max.toordinal() - nights, arrival.toordinal() + window))
    inventory = load_inventory(session, hotel.id, first, last + timedelta(days=nights), hotel.extra_bed_stock)
    open_rooms = inventory.available(arrival, departure)
    options = group_options(inventory, open_rooms, guests, arrival, departure)
    bed_rooms = sorted(inventory.extra_bed_rooms(open_rooms, guests, arrival, departure), key=lambda room: (room.total_paise, room.room_number, room.room_id))
    options.extend(BookingPlan(
        kind="extra_bed", priority="room_fit", arrival_date=arrival, departure_date=departure,
        rooms=[room], total_paise=room.total_paise,
    ) for room in bed_rooms[:2])
    if not bed_rooms and all(room.capacity < guests for room in open_rooms):
        split = _split_option(inventory, arrival=arrival, departure=departure, guests=guests)
        if split is not None:
            options.append(split)
    options.extend(_flexible_options(inventory, arrival=arrival, nights=nights, guests=guests, first=first, last=last))
    return BookingOptions(currency=hotel.currency, options=options)
