from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.connections import build_db_engine
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.reservations.models import Guest, Reservation
from app.modules.reservations.schemas import PublicReservationCreate
from app.modules.reservations.service import create_public_reservation


def _generate_rsa_keypair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def _make_jwt(private_key, *, sub: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "iss": "https://demo.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "iat": int(now.timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "test-kid"},
    )


def _seed_two_hotels(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Demo", slug="banyan-t04")
        hotel_b = Hotel(name="Other Hotel", slug="other-t04")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_std = RoomType(
            hotel_id=hotel_a.id,
            name="Standard",
            capacity=2,
            nightly_rate_paise=350000,
        )
        rt_deluxe = RoomType(
            hotel_id=hotel_a.id,
            name="Deluxe",
            capacity=4,
            nightly_rate_paise=550000,
        )
        rt_b = RoomType(
            hotel_id=hotel_b.id,
            name="Suite",
            capacity=2,
            nightly_rate_paise=700000,
        )
        session.add_all([rt_std, rt_deluxe, rt_b])
        session.flush()

        room_101 = Room(
            hotel_id=hotel_a.id, type_id=rt_std.id, number="101", operational_status="ready"
        )
        room_102 = Room(
            hotel_id=hotel_a.id,
            type_id=rt_deluxe.id,
            number="102",
            operational_status="out_of_service",
        )
        room_b1 = Room(
            hotel_id=hotel_b.id, type_id=rt_b.id, number="B1", operational_status="ready"
        )
        session.add_all([room_101, room_102, room_b1])
        session.commit()

        return {
            "hotel_a_id": hotel_a.id,
            "hotel_b_id": hotel_b.id,
            "rt_std_id": rt_std.id,
            "room_101_id": room_101.id,
            "room_102_id": room_102.id,
        }


def test_availability_booking_adjacent_overlap_snapshot_idempotency_and_cancel(
    migrated_test_engine, monkeypatch
) -> None:
    t04_db_engine = migrated_test_engine
    priv, pub = _generate_rsa_keypair()
    fake_jwk = SimpleNamespace(
        get_signing_key_from_jwt=lambda _tok: SimpleNamespace(key=pub)
    )
    test_settings = Settings(
        supabase_url="https://demo.supabase.co",
        supabase_jwt_audience="authenticated",
    )
    monkeypatch.setattr(
        "app.modules.auth.dependencies.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, test_settings, jwk_client=fake_jwk),
    )

    SessionLocal = sessionmaker(
        bind=t04_db_engine, autoflush=False, expire_on_commit=False
    )
    ids = _seed_two_hotels(SessionLocal)
    reception_id = uuid.uuid4()
    kitchen_id = uuid.uuid4()
    owner_b_id = uuid.uuid4()

    with SessionLocal() as session:
        onboard_hotel_member(
            session, hotel_slug="banyan-t04", auth_user_id=reception_id, role="reception"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t04", auth_user_id=kitchen_id, role="kitchen"
        )
        onboard_hotel_member(
            session, hotel_slug="other-t04", auth_user_id=owner_b_id, role="owner"
        )

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        arrival = today + timedelta(days=2)
        departure = arrival + timedelta(days=2)
        public_path = "/api/v1/public/banyan-t04"

        # 1. Availability excludes out_of_service room 102 and respects capacity
        avail = client.get(
            f"{public_path}/availability?arrival={arrival}&departure={departure}&guests=2"
        )
        assert avail.status_code == 200
        assert [r["room_number"] for r in avail.json()["available_rooms"]] == ["101"]

        avail_3 = client.get(
            f"{public_path}/availability?arrival={arrival}&departure={departure}&guests=3"
        )
        assert avail_3.status_code == 200
        assert avail_3.json()["available_rooms"] == []

        # 2. Idempotent booking: retry with same key does not duplicate; different payload -> 409
        payload_1 = {
            "room_id": str(ids["room_101_id"]),
            "arrival_date": arrival.isoformat(),
            "departure_date": departure.isoformat(),
            "guests": 2,
            "guest_name": "Asha Rao",
            "guest_email": "asha@example.com",
        }
        past = today - timedelta(days=1)
        for route in ("availability", "booking-options"):
            denied = client.get(f"{public_path}/{route}?arrival={past}&departure={departure}&guests=2")
            assert denied.status_code == 400
            assert denied.json()["code"] == "past_arrival"
        denied_booking = client.post(
            f"{public_path}/reservations",
            headers={"Idempotency-Key": "past-arrival"},
            json={**payload_1, "arrival_date": past.isoformat()},
        )
        assert denied_booking.status_code == 400
        assert denied_booking.json()["code"] == "past_arrival"
        assert client.get(f"{public_path}/availability?arrival={today}&departure={departure}&guests=2").status_code == 200
        r1 = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-booking-1"},
            json=payload_1,
        )
        assert r1.status_code == 201
        res_id = r1.json()["id"]
        assert r1.json()["nightly_rate_snapshot"] == 350000
        assert r1.json()["estimated_total_paise"] == 700000

        r1_retry = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-booking-1"},
            json=payload_1,
        )
        assert r1_retry.status_code == 200
        assert r1_retry.json()["id"] == res_id
        assert r1_retry.json()["booking_reference"] == r1.json()["booking_reference"]

        r1_conflict_idem = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-booking-1"},
            json={**payload_1, "guest_name": "Different Guest"},
        )
        assert r1_conflict_idem.status_code == 409
        assert r1_conflict_idem.json()["code"] == "idempotency_conflict"

        # 3. Overlapping booking rejected (409)
        overlap = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-overlap"},
            json={
                **payload_1,
                "arrival_date": (arrival + timedelta(days=1)).isoformat(),
                "departure_date": (departure + timedelta(days=1)).isoformat(),
            },
        )
        assert overlap.status_code == 409
        assert overlap.json()["code"] == "room_unavailable"

        # 4. Adjacent booking starts on the first reservation's departure date
        # Also test rate snapshot immutability after changing room_type rate
        with SessionLocal() as session:
            rt = session.get(RoomType, ids["rt_std_id"])
            assert rt is not None
            rt.nightly_rate_paise = 420000
            session.commit()

        adjacent = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-adjacent"},
            json={
                **payload_1,
                "arrival_date": departure.isoformat(),
                "departure_date": (departure + timedelta(days=2)).isoformat(),
                "guest_name": "Vikram Mehta",
            },
        )
        assert adjacent.status_code == 201
        assert adjacent.json()["nightly_rate_snapshot"] == 420000

        # Original reservation kept its immutable 350000 snapshot
        staff_list = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/reservations",
            headers={"Authorization": f"Bearer {_make_jwt(priv, sub=str(reception_id))}"},
        )
        assert staff_list.status_code == 200
        by_id = {item["id"]: item for item in staff_list.json()["items"]}
        assert len(by_id) == 2
        assert by_id[res_id]["nightly_rate_snapshot"] == 350000
        assert by_id[adjacent.json()["id"]]["nightly_rate_snapshot"] == 420000

        # 5. Cancellation permissions, invalid transition, and freeing dates
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/reservations/{res_id}/cancel",
                headers={"Authorization": f"Bearer {_make_jwt(priv, sub=str(kitchen_id))}"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/reservations/{res_id}/cancel",
                headers={"Authorization": f"Bearer {_make_jwt(priv, sub=str(owner_b_id))}"},
            ).status_code
            == 404
        )

        cancelled = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/reservations/{res_id}/cancel",
            headers={"Authorization": f"Bearer {_make_jwt(priv, sub=str(reception_id))}"},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"

        # Re-cancelling -> 409 invalid transition
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/reservations/{res_id}/cancel",
                headers={
                    "Authorization": f"Bearer {_make_jwt(priv, sub=str(reception_id))}"
                },
            ).status_code
            == 409
        )

        # The cancelled reservation's dates are free again and rebookable
        reavail = client.get(
            f"{public_path}/availability?arrival={arrival}&departure={departure}&guests=2"
        )
        assert [r["room_number"] for r in reavail.json()["available_rooms"]] == ["101"]

        rebook = client.post(
            "/api/v1/public/banyan-t04/reservations",
            headers={"Idempotency-Key": "idem-rebook"},
            json=payload_1,
        )
        assert rebook.status_code == 201
    finally:
        app.dependency_overrides.clear()


def test_concurrent_overlapping_bookings_with_independent_db_connections(
    migrated_test_engine, monkeypatch,
) -> None:
    t04_db_engine = migrated_test_engine
    SessionLocal = sessionmaker(
        bind=t04_db_engine, autoflush=False, expire_on_commit=False
    )
    ids = _seed_two_hotels(SessionLocal)

    # First verify PostgreSQL exclusion constraint directly across two concurrent transactions
    barrier_db = threading.Barrier(2)

    def raw_insert_worker(idx: int) -> str:
        with SessionLocal() as session:
            guest = Guest(hotel_id=ids["hotel_a_id"], name=f"Concurrent Guest {idx}")
            session.add(guest)
            session.flush()
            session.add(
                Reservation(
                    hotel_id=ids["hotel_a_id"],
                    guest_id=guest.id,
                    room_id=ids["room_101_id"],
                    arrival_date=date(2027, 1, 10),
                    departure_date=date(2027, 1, 12),
                    guests_count=1,
                    status="confirmed",
                    nightly_rate_snapshot=350000,
                    booking_reference=f"CONC-{idx}",
                )
            )
            barrier_db.wait(timeout=15)
            try:
                session.commit()
                return "committed"
            except IntegrityError:
                session.rollback()
                return "excluded"
            except OperationalError as exc:
                # Two raw concurrent GiST exclusion-constraint inserts without Room FOR UPDATE
                # can trigger PostgreSQL 40P01 (DeadlockDetected) alongside 23P01 (ExclusionViolation).
                if getattr(exc.orig, "sqlstate", None) == "40P01":
                    session.rollback()
                    return "excluded"
                raise

    with ThreadPoolExecutor(max_workers=2) as pool:
        db_outcomes = list(pool.map(raw_insert_worker, [1, 2]))

    assert sorted(db_outcomes) == ["committed", "excluded"]

    # Second verify service-layer race handling on a fresh date range with two independent connections
    barrier_svc = threading.Barrier(2)

    def service_worker(idx: int) -> str:
        with SessionLocal() as session:
            barrier_svc.wait(timeout=15)
            try:
                create_public_reservation(
                    session,
                    slug="banyan-t04",
                    payload=PublicReservationCreate(
                        room_id=ids["room_101_id"],
                        arrival_date=date(2027, 2, 10),
                        departure_date=date(2027, 2, 12),
                        guests=1,
                        guest_name=f"Service Concurrent {idx}",
                    ),
                    idempotency_key=f"svc-conc-{idx}",
                )
                return "created"
            except AppError as exc:
                assert exc.status_code == 409
                return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        svc_outcomes = list(pool.map(service_worker, [1, 2]))

    assert sorted(svc_outcomes) == ["conflict", "created"]

    with SessionLocal() as session:
        count = session.scalar(
            select(func.count())
            .select_from(Reservation)
            .where(
                Reservation.room_id == ids["room_101_id"],
                Reservation.status == "confirmed",
            )
        )
        assert count == 2

    # Make both requests miss the initial idempotency lookup before either locks the room.
    from app.modules.reservations import service as reservation_service

    barrier_replay = threading.Barrier(2)
    requests = threading.local()
    load_replay = reservation_service._load_public_reservation_by_idempotency

    def simultaneous_lookup(*args, **kwargs):
        found = load_replay(*args, **kwargs)
        if not getattr(requests, "looked_up", False):
            requests.looked_up = True
            assert found is None
            barrier_replay.wait(timeout=15)
        return found

    monkeypatch.setattr(reservation_service, "_load_public_reservation_by_idempotency", simultaneous_lookup)
    payload = PublicReservationCreate(
        room_id=ids["room_101_id"], arrival_date=date(2027, 3, 10), departure_date=date(2027, 3, 12),
        guests=1, guest_name="Concurrent Retry (Demo)",
    )

    def retry_worker(_):
        with SessionLocal() as session:
            return create_public_reservation(session, slug="banyan-t04", payload=payload, idempotency_key="parallel-replay")

    with ThreadPoolExecutor(max_workers=2) as pool:
        left, right = pool.map(retry_worker, [1, 2])
    assert left[0].id == right[0].id
    assert {left[1], right[1]} == {True, False}


def test_assistant_confirmation_rechecks_room_after_public_booking(migrated_test_engine, monkeypatch):
    session_factory = sessionmaker(bind=migrated_test_engine, expire_on_commit=False)
    ids = _seed_two_hotels(session_factory)
    monkeypatch.setattr("app.agents.router.get_settings", lambda: Settings(agent_provider="fake", rag_provider="fake"))

    def test_db():
        with session_factory() as session:
            yield session

    path = "/api/v1/public/banyan-t04/assistant/messages"
    app.dependency_overrides[get_db] = test_db
    try:
        client = TestClient(app)
        prepared = client.post(path, json={"message": "Book room 101 from 2027-01-10 to 2027-01-12 for 1 guest name Alex Demo"})
        assert prepared.status_code == 200
        offer = prepared.json()
        assert offer["status"] == "awaiting_confirmation"
        with session_factory() as session:
            create_public_reservation(session, slug="banyan-t04", payload=PublicReservationCreate(
                room_id=ids["room_101_id"], arrival_date=date(2027, 1, 10),
                departure_date=date(2027, 1, 12), guests=1, guest_name="Desk Journey Demo",
            ))
        confirmed = client.post(path, json={
            "message": "Confirm booking", "conversation_id": offer["conversation_id"],
            "confirm_action_id": offer["pending_actions"][0]["action_id"],
        })
        assert confirmed.status_code == 200
        result = confirmed.json()["tool_results"][0]
        assert result["status"] == "failed"
        assert result["summary"]["code"] == "room_unavailable"
        with session_factory() as session:
            assert session.scalar(select(func.count(Reservation.id)).where(Reservation.room_id == ids["room_101_id"])) == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
