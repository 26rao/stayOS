from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.hotels.schemas import HotelBookingPolicy
from app.modules.realtime.models import OutboxEvent
from app.modules.reservations import groups
from app.modules.reservations.booking_options import get_booking_options
from app.modules.reservations.booking_policy import update_booking_policy
from app.modules.reservations.models import BookingGroup, Guest, Reservation
from app.modules.reservations.schemas import BookingRoomSelection, GroupReservationCreate, PublicReservationCreate
from app.modules.reservations.service import create_public_reservation, get_public_availability, list_hotel_reservations


@pytest.fixture
def hotel_factory(migrated_test_engine):
    factory = sessionmaker(migrated_test_engine, expire_on_commit=False)

    def create(slug, capacities, *, bed_stock=0, max_nights=90):
        with factory() as session:
            hotel = Hotel(name="Fictional test hotel", slug=slug, extra_bed_stock=bed_stock, max_stay_nights=max_nights)
            session.add(hotel)
            session.flush()
            rooms = []
            for index, capacity in enumerate(capacities, 1):
                category = RoomType(
                    hotel_id=hotel.id, name=f"Category {index}", capacity=capacity,
                    nightly_rate_paise=capacity * 10000, maximum_occupancy=capacity + 1 if bed_stock else None,
                    extra_bed_limit=1 if bed_stock else 0, extra_bed_rate_paise=5000 if bed_stock else 0,
                )
                session.add(category)
                session.flush()
                room = Room(hotel_id=hotel.id, type_id=category.id, number=str(100 + index))
                session.add(room)
                rooms.append(room)
            session.commit()
            return hotel.id, [room.id for room in rooms]

    return factory, create


def local_today():
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def dates():
    first = local_today() + timedelta(days=14)
    return first, first + timedelta(days=2)


def group_payload(arrival, departure, rooms, *, guests=None, total=None):
    return GroupReservationCreate(
        arrival_date=arrival, departure_date=departure,
        guests=guests if guests is not None else sum(item.guests for item in rooms),
        rooms=rooms, expected_total_paise=total if total is not None else (departure - arrival).days * 40000,
        guest_name="Recovery Test Guest",
    )


def room_leg(room, arrival, departure, guests=2, beds=0):
    return BookingRoomSelection(
        room_id=room, arrival_date=arrival, departure_date=departure, guests=guests, extra_beds=beds,
    )


def reserve(session, slug, room, arrival, departure):
    return create_public_reservation(session, slug=slug, payload=PublicReservationCreate(
        room_id=room, arrival_date=arrival, departure_date=departure, guests=1, guest_name="Scheduling Test Guest",
    ))[0]


def test_group_options_and_single_room_compatibility(hotel_factory):
    factory, create = hotel_factory
    slug = "test-recovery-groups"
    hotel_id, rooms = create(slug, [2, 2, 3, 3])
    start, end = dates()
    with factory() as session:
        for guests, expected in ((4, [2, 2]), (5, [2, 3]), (6, [3, 3])):
            options = get_booking_options(session, slug=slug, arrival=start, departure=end, guests=guests).options
            cheapest = next(option for option in options if option.kind == "group")
            assert sorted(room.guests for room in cheapest.rooms) == expected
            assert len({room.room_id for room in cheapest.rooms}) == len(cheapest.rooms)
            assert cheapest.total_paise == 2 * guests * 10000

        assert get_public_availability(session, slug=slug, arrival_date=start, departure_date=end, guests=4).available_rooms == []
        assert len(get_public_availability(session, slug=slug, arrival_date=start, departure_date=end, guests=2).available_rooms) == 4
        payload = group_payload(start, end, [room_leg(room, start, end) for room in rooms[:2]])
        booking, replay = groups.create_group_reservation(session, slug=slug, payload=payload, idempotency_key="group-retry")
        assert not replay and len(booking.rooms) == 2
        reordered = payload.model_copy(update={"rooms": list(reversed(payload.rooms))})
        same, replay = groups.create_group_reservation(session, slug=slug, payload=reordered, idempotency_key="group-retry")
        assert replay and same == booking
        with pytest.raises(AppError, match="different group request"):
            groups.create_group_reservation(session, slug=slug, payload=payload.model_copy(update={"guest_name": "Other Test Guest"}), idempotency_key="group-retry")
        reservations = list_hotel_reservations(session, hotel_id=hotel_id).items
        assert {row.group_booking_reference for row in reservations} == {booking.booking_reference}


def test_atomic_group_rollback_and_tenant_scope(hotel_factory, monkeypatch):
    factory, create = hotel_factory
    slug = "test-recovery-atomic"
    hotel_id, rooms = create(slug, [2, 2])
    _, other_rooms = create("test-recovery-other-tenant", [2])
    start, end = dates()
    with factory() as session:
        mixed = group_payload(start, end, [room_leg(rooms[0], start, end), room_leg(other_rooms[0], start, end)])
        with pytest.raises(AppError) as denied:
            groups.create_group_reservation(session, slug=slug, payload=mixed, idempotency_key="other-tenant")
        assert denied.value.code == "not_found"

    real_enqueue = groups.enqueue_outbox_event
    emitted = 0

    def fail_second_event(*args, **kwargs):
        nonlocal emitted
        emitted += 1
        if emitted == 2:
            raise IntegrityError("synthetic outbox failure", None, Exception("fixture"))
        return real_enqueue(*args, **kwargs)

    monkeypatch.setattr(groups, "enqueue_outbox_event", fail_second_event)
    with factory() as session:
        payload = group_payload(start, end, [room_leg(room, start, end) for room in rooms])
        with pytest.raises(AppError) as failure:
            groups.create_group_reservation(session, slug=slug, payload=payload, idempotency_key="atomic-drop")
        assert failure.value.code == "conflict" and emitted == 2
        for model in (BookingGroup, Reservation, Guest, OutboxEvent):
            assert session.scalar(select(func.count()).select_from(model).where(model.hotel_id == hotel_id)) == 0


def test_concurrent_same_and_different_group_requests(hotel_factory):
    factory, create = hotel_factory
    slug = "test-recovery-concurrent"
    hotel_id, rooms = create(slug, [2, 2])
    start, end = dates()

    def race(keys, arrival, departure):
        barrier = Barrier(2)
        payload = group_payload(arrival, departure, [room_leg(room, arrival, departure) for room in rooms])

        def call(entry):
            index, key = entry
            selected = payload if index == 0 else payload.model_copy(update={"rooms": list(reversed(payload.rooms))})
            with factory() as session:
                barrier.wait(timeout=25)
                try:
                    booking, replay = groups.create_group_reservation(session, slug=slug, payload=selected, idempotency_key=key)
                    return (booking.booking_reference, replay)
                except AppError as error:
                    return (error.code, False)

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(call, enumerate(keys)))

    first, second = race(("same", "same"), start, end)
    assert first[0] == second[0] and {first[1], second[1]} == {True, False}
    distinct = race(("different-a", "different-b"), end, end + timedelta(days=2))
    assert sum(ref == "room_unavailable" for ref, _ in distinct) == 1
    with factory() as session:
        assert session.scalar(select(func.count(BookingGroup.id)).where(BookingGroup.hotel_id == hotel_id)) == 2
        assert session.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel_id)) == 4


def test_extra_bed_policy_stock_overlap_and_cancellation(hotel_factory):
    factory, create = hotel_factory
    slug = "test-recovery-extra-beds"
    hotel_id, rooms = create(slug, [2, 2], bed_stock=1)
    start, end = dates()
    with factory() as session:
        options = get_booking_options(session, slug=slug, arrival=start, departure=end, guests=3).options
        assert any(option.kind == "extra_bed" and option.total_paise == 50000 for option in options)
        larger_party = get_booking_options(session, slug=slug, arrival=start, departure=end, guests=5).options
        combined = next(option for option in larger_party if option.kind == "group")
        assert sorted(room.guests for room in combined.rooms) == [2, 3]
        assert sum(room.extra_beds for room in combined.rooms) == 1 and combined.total_paise == 90000
        invalid = group_payload(start, end, [room_leg(rooms[0], start, end, 4, 2)], total=60000)
        with pytest.raises(AppError) as occupancy:
            groups.create_group_reservation(session, slug=slug, payload=invalid, idempotency_key="occupancy")
        assert occupancy.value.code == "capacity_exceeded"
        session.rollback()

        accepted = group_payload(start, end, [room_leg(rooms[0], start, end, 3, 1)], total=50000)
        booked, _ = groups.create_group_reservation(session, slug=slug, payload=accepted, idempotency_key="extra-beds-a")
        assert booked.rooms[0].extra_beds == 1 and booked.rooms[0].extra_bed_rate_snapshot == 5000
        other_start = start + timedelta(days=1)
        other_end = end + timedelta(days=1)
        overlap = group_payload(other_start, other_end, [room_leg(rooms[1], other_start, other_end, 3, 1)], total=50000)
        with pytest.raises(AppError) as conflict:
            groups.create_group_reservation(session, slug=slug, payload=overlap, idempotency_key="extra-beds-b")
        assert conflict.value.code == "extra_beds_unavailable"
        session.rollback()
        with pytest.raises(AppError) as committed:
            update_booking_policy(session, hotel_id, HotelBookingPolicy(max_stay_nights=90, extra_bed_stock=0))
        assert committed.value.code == "extra_beds_already_reserved"
        session.rollback()

        assert not any(option.kind == "extra_bed" for option in get_booking_options(session, slug=slug, arrival=start, departure=end, guests=3).options)
        session.get(Reservation, booked.rooms[0].id).status = "cancelled"
        session.commit()
        assert any(option.kind == "extra_bed" for option in get_booking_options(session, slug=slug, arrival=start, departure=end, guests=3).options)


def test_split_covers_every_night_and_flexible_dates_keep_duration(hotel_factory):
    factory, create = hotel_factory
    slug = "test-recovery-split"
    _, rooms = create(slug, [2, 2])
    start = local_today()
    transfer = start + timedelta(days=2)
    end = start + timedelta(days=4)
    with factory() as session:
        reserve(session, slug, rooms[0], transfer, end)
        reserve(session, slug, rooms[1], start, transfer)
        options = get_booking_options(session, slug=slug, arrival=start, departure=end, guests=2).options
        split = next(option for option in options if option.kind == "split")
        assert [(room.arrival_date, room.departure_date, room.guests) for room in split.rooms] == [(start, transfer, 2), (transfer, end, 2)]
        nearby = [option for option in options if option.kind == "flexible"]
        assert nearby and all(option.arrival_date >= start and (option.departure_date - option.arrival_date).days == 4 for option in nearby)
        assert all(0 < (option.arrival_date - start).days <= 7 for option in nearby)

        gap = [split.rooms[0], split.rooms[1].model_copy(update={"arrival_date": transfer + timedelta(days=1)})]
        with pytest.raises(AppError) as invalid:
            groups.create_group_reservation(session, slug=slug, payload=group_payload(start, end, gap, guests=2, total=split.total_paise), idempotency_key="gap")
        assert invalid.value.code == "invalid_room_allocation"
        booked, _ = groups.create_group_reservation(session, slug=slug, payload=group_payload(start, end, split.rooms, guests=2, total=split.total_paise), idempotency_key="contiguous")
        assert [(room.room_id, room.nights) for room in booked.rooms] == [(rooms[0], 2), (rooms[1], 2)]


def test_long_stay_cross_year_leap_dates_and_limit(hotel_factory):
    factory, create = hotel_factory
    slug = "test-recovery-long-stay"
    _, rooms = create(slug, [2], max_nights=30)
    year = local_today().year + 1
    leap_year = next(year for year in range(year, year + 9) if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))
    with factory() as session:
        for start, nights in ((date(year, 12, 28), 7), (date(leap_year, 2, 23), 14), (date(leap_year, 5, 25), 30)):
            room = get_public_availability(session, slug=slug, arrival_date=start, departure_date=start + timedelta(days=nights), guests=2).available_rooms[0]
            assert room.nights == nights and room.estimated_total_paise == nights * 20000
        allowed = reserve(session, slug, rooms[0], date(year, 12, 28), date(year + 1, 1, 4))
        assert allowed.nights == 7
        start = local_today() + timedelta(days=50)
        with pytest.raises(AppError) as too_long:
            reserve(session, slug, rooms[0], start, start + timedelta(days=31))
        assert too_long.value.code == "stay_too_long"


def test_assistant_recovers_prepares_and_requires_same_conversation_confirmation(hotel_factory, monkeypatch):
    factory, create = hotel_factory
    slug = "test-recovery-assistant"
    hotel_id, _ = create(slug, [2, 2])
    start, end = dates()

    def test_db():
        with factory() as session:
            yield session

    monkeypatch.setattr("app.agents.router.get_settings", lambda: Settings(agent_provider="fake", rag_provider="fake"))
    monkeypatch.setitem(app.dependency_overrides, get_db, test_db)
    # Keep this conversation's Redis rate-limit counters separate from other tests.
    client = TestClient(app, client=("192.0.2.70", 50000))
    path = f"/api/v1/public/{slug}/assistant/messages"
    search = client.post(path, json={"message": f"Find a group stay from {start} to {end} for 4 guests"})
    assert search.status_code == 200
    conversation = search.json()["conversation_id"]
    quote = search.json()["tool_results"][0]["summary"]["options"][0]
    assert quote["kind"] == "group" and quote["total_paise"] == 80000
    prepare = {"conversation_id": conversation, "idempotency_key": "prepare-retry-fixture",
               "message": f"Prepare group option 1 from {start} to {end} for 4 guests name Alex Demo"}
    prepared = client.post(path, json=prepare)
    assert prepared.status_code == 200
    assert prepared.json()["status"] == "awaiting_confirmation"
    action = prepared.json()["pending_actions"][0]["action_id"]
    retry = client.post(path, json=prepare)
    assert retry.json()["pending_actions"] == prepared.json()["pending_actions"]
    with factory() as session:
        assert session.scalar(select(func.count(BookingGroup.id)).where(BookingGroup.hotel_id == hotel_id)) == 0

    confirm = {"message": "Confirm booking", "confirm_action_id": action}
    denied = client.post(path, json=confirm)
    assert denied.json()["tool_results"][0]["summary"]["code"] == "pending_action_not_found"
    done = client.post(path, json={**confirm, "conversation_id": conversation})
    assert done.status_code == 200 and done.json()["status"] == "completed"
    assert done.json()["tool_results"][0]["summary"]["booking_reference"].startswith("STG-")
    with factory() as session:
        assert session.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel_id)) == 2
