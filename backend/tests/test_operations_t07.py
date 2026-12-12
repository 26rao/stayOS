from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.models import Membership
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import StaffTask
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.service import hash_guest_token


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


def test_operations_routing_deterministic_scheduling_roles_and_room_ready(
    migrated_test_engine, monkeypatch
) -> None:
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
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )

    owner_a_uid = uuid.uuid4()
    hk1_uid = uuid.uuid4()
    hk2_uid = uuid.uuid4()
    hk_inactive_uid = uuid.uuid4()
    maint_uid = uuid.uuid4()
    kitchen_uid = uuid.uuid4()
    owner_b_uid = uuid.uuid4()

    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Ops", slug="banyan-t07")
        hotel_b = Hotel(name="Other Ops", slug="other-t07")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id, name="Standard", capacity=2, nightly_rate_paise=350000
        )
        session.add(rt_a)
        session.flush()

        room_101 = Room(
            hotel_id=hotel_a.id,
            type_id=rt_a.id,
            number="101",
            operational_status="dirty",
        )
        session.add(room_101)
        session.flush()

        guest = Guest(hotel_id=hotel_a.id, name="Priya Sharma")
        session.add(guest)
        session.flush()

        today = date(2026, 12, 20)
        res = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_101.id,
            arrival_date=today,
            departure_date=today + timedelta(days=2),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=350000,
            booking_reference="STY-T07OPS",
        )
        session.add(res)
        session.flush()

        stay = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res.id,
            room_id=room_101.id,
            checked_in_at=datetime.now(timezone.utc),
        )
        session.add(stay)
        session.flush()

        guest_token = "guest-secret-t07"
        session.add(
            GuestSession(
                hotel_id=hotel_a.id,
                stay_id=stay.id,
                token_hash=hash_guest_token(guest_token),
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="banyan-t07", auth_user_id=owner_a_uid, role="owner"
        )
        # Ensure explicit deterministic created_at order for hk1 < hk2
        hk1_m = onboard_hotel_member(
            session, hotel_slug="banyan-t07", auth_user_id=hk1_uid, role="housekeeping"
        )
        hk2_m = onboard_hotel_member(
            session, hotel_slug="banyan-t07", auth_user_id=hk2_uid, role="housekeeping"
        )
        hk_inactive = onboard_hotel_member(
            session,
            hotel_slug="banyan-t07",
            auth_user_id=hk_inactive_uid,
            role="housekeeping",
        )
        hk1_m.created_at = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
        hk2_m.created_at = datetime(2026, 1, 2, 0, 0, tzinfo=timezone.utc)
        hk_inactive.active = False

        kit_m = onboard_hotel_member(
            session, hotel_slug="banyan-t07", auth_user_id=kitchen_uid, role="kitchen"
        )
        onboard_hotel_member(
            session, hotel_slug="other-t07", auth_user_id=owner_b_uid, role="owner"
        )
        session.commit()

        hotel_a_id = hotel_a.id
        room_101_id = room_101.id
        hk1_mid = hk1_m.id
        hk2_mid = hk2_m.id
        kit_mid = kit_m.id

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        g_hdr = {"Authorization": f"Bearer {guest_token}"}
        own_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(owner_a_uid))}"}
        hk1_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(hk1_uid))}"}
        hk2_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(hk2_uid))}"}
        kit_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(kitchen_uid))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(owner_b_uid))}"}

        # 1. Maintenance request when NO maintenance staff exist -> unassigned pending task
        req_maint = client.post(
            "/api/v1/guest/requests",
            headers=g_hdr,
            json={
                "category": "plumbing",
                "description": "Bathroom sink tap is dripping",
                "priority": "high",
            },
        )
        assert req_maint.status_code == 201
        assert req_maint.json()["department"] == "maintenance"
        assert req_maint.json()["status"] == "open"
        maint_task_id = req_maint.json()["task_id"]

        # Auto-assign fails cleanly with 409 when no eligible staff exist
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{maint_task_id}/assign",
                headers=own_hdr,
                json={},
            ).status_code
            == 409
        )

        # 2. Deterministic least-open-tasks scheduling for housekeeping (hk1 then hk2 then hk1)
        r_hk1 = client.post(
            "/api/v1/guest/requests",
            headers=g_hdr,
            json={"category": "towels", "description": "2 extra bath towels"},
        )
        assert r_hk1.status_code == 201
        t1_id = r_hk1.json()["task_id"]

        r_hk2 = client.post(
            "/api/v1/guest/requests",
            headers=g_hdr,
            json={"category": "cleaning", "description": "Clean room 101"},
        )
        assert r_hk2.status_code == 201
        t2_id = r_hk2.json()["task_id"]

        r_hk3 = client.post(
            "/api/v1/guest/requests",
            headers=g_hdr,
            json={"category": "amenities", "description": "Refill shampoo"},
        )
        assert r_hk3.status_code == 201
        t3_id = r_hk3.json()["task_id"]

        # Guest sees all 4 requests
        g_reqs = client.get("/api/v1/guest/requests", headers=g_hdr)
        assert g_reqs.status_code == 200
        assert g_reqs.json()["total"] == 4

        with SessionLocal() as session:
            t1 = session.get(StaffTask, uuid.UUID(t1_id))
            t2 = session.get(StaffTask, uuid.UUID(t2_id))
            t3 = session.get(StaffTask, uuid.UUID(t3_id))
            assert t1.assigned_membership_id == hk1_mid
            assert t2.assigned_membership_id == hk2_mid
            assert t3.assigned_membership_id == hk1_mid

        # 3. Role checks & cross-tenant isolation
        # Kitchen cannot assign or transition tasks
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t1_id}/transition",
                headers=kit_hdr,
                json={"target_status": "in_progress"},
            ).status_code
            == 403
        )
        # Housekeeping cannot view maintenance department or transition another housekeeper's task
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_a_id}/tasks?department=maintenance",
                headers=hk1_hdr,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t2_id}/transition",
                headers=hk1_hdr,
                json={"target_status": "in_progress"},
            ).status_code
            == 403
        )
        # Owner cannot assign incompatible kitchen member to housekeeping task (400)
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t1_id}/assign",
                headers=own_hdr,
                json={"membership_id": str(kit_mid)},
            ).status_code
            == 400
        )
        # Cross-tenant owner gets 404
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_a_id}/tasks", headers=oth_hdr
            ).status_code
            == 404
        )

        # 4. State machine validation + blocking maintenance keeps room dirty
        # Cannot jump assigned -> completed directly (409)
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t2_id}/transition",
                headers=hk2_hdr,
                json={"target_status": "completed"},
            ).status_code
            == 409
        )

        # Start and complete cleaning task t2 while maintenance task is still open -> room stays dirty
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t2_id}/transition",
                headers=hk2_hdr,
                json={"target_status": "in_progress"},
            ).status_code
            == 200
        )
        done_t2 = client.post(
            f"/api/v1/hotels/{hotel_a_id}/tasks/{t2_id}/transition",
            headers=hk2_hdr,
            json={"target_status": "completed"},
        )
        assert done_t2.status_code == 200
        assert done_t2.json()["completed_at"] is not None

        with SessionLocal() as session:
            assert session.get(Room, room_101_id).operational_status == "dirty"

        # 5. Now onboard maintenance staff, complete maintenance task, and complete hk task t1 -> room becomes ready!
        with SessionLocal() as session:
            onboard_hotel_member(
                session, hotel_slug="banyan-t07", auth_user_id=maint_uid, role="maintenance"
            )
        maint_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(maint_uid))}"}

        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{maint_task_id}/assign",
                headers=maint_hdr,
                json={},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{maint_task_id}/transition",
                headers=maint_hdr,
                json={"target_status": "in_progress"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{maint_task_id}/transition",
                headers=maint_hdr,
                json={"target_status": "completed"},
            ).status_code
            == 200
        )

        # Complete housekeeping task t1 -> no blocking maintenance -> room 101 transitions dirty -> ready!
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t1_id}/transition",
                headers=hk1_hdr,
                json={"target_status": "in_progress"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{t1_id}/transition",
                headers=hk1_hdr,
                json={"target_status": "completed"},
            ).status_code
            == 200
        )

        with SessionLocal() as session:
            assert session.get(Room, room_101_id).operational_status == "ready"
    finally:
        app.dependency_overrides.clear()
