from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker
from zoneinfo import ZoneInfo

from app.core.config import Settings
from app.core.security import reset_rate_limiter
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.models import STAFF_ROLES
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import StaffTask
from app.modules.orders.models import InventoryItem, MenuItem, Order, OrderItem
from app.modules.reservations.schemas import PublicReservationCreate
from app.modules.reservations.service import create_public_reservation


def _make_rs256_keys():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, priv.public_key()


def _make_jwt(private_key, *, sub: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": sub,
            "email": email,
            "iss": "https://demo.supabase.co/auth/v1",
            "aud": "authenticated",
            "exp": int((now + timedelta(minutes=15)).timestamp()),
            "iat": int(now.timestamp()),
        },
        private_key,
        algorithm="RS256",
        headers={"kid": "mgr-kid"},
    )


def test_effective_cors_origins_includes_configured_frontend_base_url() -> None:
    s = Settings(
        app_env="production",
        cors_origins=[],
        frontend_base_url="https://stay-os-eight.vercel.app/",
    )
    assert s.effective_cors_origins == ["https://stay-os-eight.vercel.app"]

    s_both = Settings(
        app_env="production",
        cors_origins=["https://custom.stayos.app/"],
        frontend_base_url="https://stay-os-eight.vercel.app",
    )
    assert s_both.effective_cors_origins == [
        "https://custom.stayos.app",
        "https://stay-os-eight.vercel.app",
    ]


def test_manager_role_permission_matrix_and_tenant_isolation(
    migrated_test_engine, monkeypatch
) -> None:
    assert "manager" in STAFF_ROLES

    priv, pub = _make_rs256_keys()
    fake_jwk = SimpleNamespace(
        get_signing_key_from_jwt=lambda _tok: SimpleNamespace(key=pub)
    )
    auth_settings = Settings(
        supabase_url="https://demo.supabase.co",
        supabase_jwt_audience="authenticated",
        rate_limit_enabled=False,
    )
    monkeypatch.setattr(
        "app.modules.auth.dependencies.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, auth_settings, jwk_client=fake_jwk),
    )

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Manager Test", slug="banyan-mgr", timezone="Asia/Kolkata")
        hotel_b = Hotel(name="Other Hotel", slug="other-mgr", timezone="Asia/Kolkata")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt = RoomType(
            hotel_id=hotel_a.id, name="Deluxe", capacity=2, nightly_rate_paise=450000
        )
        session.add(rt)
        session.flush()

        room_101 = Room(hotel_id=hotel_a.id, type_id=rt.id, number="101")
        room_102 = Room(hotel_id=hotel_a.id, type_id=rt.id, number="102")
        session.add_all([room_101, room_102])
        session.flush()

        inv = InventoryItem(
            hotel_id=hotel_a.id,
            name="Roasted Coffee",
            unit="kg",
            quantity=Decimal("2.000"),
            reorder_threshold=Decimal("1.000"),
        )
        menu = MenuItem(
            hotel_id=hotel_a.id,
            name="Masala Chai",
            price_paise=15000,
            available=True,
        )
        session.add_all([inv, menu])
        session.flush()

        mgr_uid = uuid.uuid4()
        hk_uid = uuid.uuid4()
        onboard_hotel_member(session, hotel_slug="banyan-mgr", auth_user_id=mgr_uid, role="manager")
        hk_mem = onboard_hotel_member(session, hotel_slug="banyan-mgr", auth_user_id=hk_uid, role="housekeeping")

        task = StaffTask(
            hotel_id=hotel_a.id,
            room_id=room_101.id,
            department="housekeeping",
            title="Prepare room 101",
            status="pending",
            due_at=datetime.now(timezone.utc) + timedelta(hours=2),
        )
        session.add(task)
        session.commit()

        today_ist = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        booking, _ = create_public_reservation(
            session,
            slug="banyan-mgr",
            payload=PublicReservationCreate(
                room_id=room_101.id,
                arrival_date=today_ist,
                departure_date=today_ist + timedelta(days=2),
                guests=2,
                guest_name="Meera Iyer",
                guest_email="meera@example.com",
            ),
            idempotency_key="mgr-res-1",
        )
        booking_cancel, _ = create_public_reservation(
            session,
            slug="banyan-mgr",
            payload=PublicReservationCreate(
                room_id=room_102.id,
                arrival_date=today_ist + timedelta(days=3),
                departure_date=today_ist + timedelta(days=5),
                guests=1,
                guest_name="Rohan Sen",
                guest_email="rohan@example.com",
            ),
            idempotency_key="mgr-res-2",
        )

        hotel_a_id = str(hotel_a.id)
        hotel_b_id = str(hotel_b.id)
        room_101_id = str(room_101.id)
        room_type_id = str(rt.id)
        res_id = str(booking.id)
        cancel_res_id = str(booking_cancel.id)
        task_id = str(task.id)
        hk_mem_id = str(hk_mem.id)
        menu_id = menu.id
        inv_id = str(inv.id)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    reset_rate_limiter()
    try:
        client = TestClient(app)
        mgr_headers = {
            "Authorization": f"Bearer {_make_jwt(priv, sub=str(mgr_uid), email='manager@banyan.example')}"
        }

        # 1. Backend /me returns verified manager role
        me_res = client.get("/api/v1/me", headers=mgr_headers)
        assert me_res.status_code == 200
        assert me_res.json()["memberships"] == [
            {
                "hotel_id": hotel_a_id,
                "hotel_name": "Banyan Manager Test",
                "hotel_slug": "banyan-mgr",
                "hotel_timezone": "Asia/Kolkata",
                "role": "manager",
            }
        ]

        # 2. Operational permissions granted to manager
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/rooms", headers=mgr_headers).status_code == 200
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_101_id}",
                headers=mgr_headers,
                json={"operational_status": "dirty"},
            ).status_code
            == 200
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_101_id}",
                headers=mgr_headers,
                json={"operational_status": "ready"},
            ).status_code
            == 200
        )
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/reservations", headers=mgr_headers).status_code == 200
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/reservations/{cancel_res_id}/cancel",
                headers=mgr_headers,
            ).status_code
            == 200
        )
        checkin_res = client.post(
            f"/api/v1/hotels/{hotel_a_id}/reservations/{res_id}/check-in",
            headers=mgr_headers,
        )
        assert checkin_res.status_code == 201
        stay_id = checkin_res.json()["id"]

        with SessionLocal() as session:
            order = Order(
                hotel_id=uuid.UUID(hotel_a_id),
                stay_id=uuid.UUID(stay_id),
                status="placed",
                total_paise=15000,
            )
            session.add(order)
            session.flush()
            session.add(
                OrderItem(
                    hotel_id=uuid.UUID(hotel_a_id),
                    order_id=order.id,
                    menu_item_id=menu_id,
                    quantity=1,
                    unit_price_snapshot=15000,
                )
            )
            session.commit()
            order_id = str(order.id)

        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/guest-session",
                headers=mgr_headers,
            ).status_code
            == 201
        )
        assert (
            client.get(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_101_id}/qr",
                headers=mgr_headers,
            ).status_code
            == 200
        )
        inv_res = client.get(
            f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/invoice",
            headers=mgr_headers,
        )
        assert inv_res.status_code == 200
        fin_res = client.post(
            f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/finalize-invoice",
            headers=mgr_headers,
        )
        assert fin_res.status_code == 200

        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{task_id}/assign",
                headers=mgr_headers,
                json={"membership_id": hk_mem_id},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/tasks/{task_id}/transition",
                headers=mgr_headers,
                json={"target_status": "in_progress"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/orders/{order_id}/transition",
                headers=mgr_headers,
                json={"target_status": "accepted"},
            ).status_code
            == 200
        )
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/notifications", headers=mgr_headers).status_code == 200
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/feedback", headers=mgr_headers).status_code == 200
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/inventory", headers=mgr_headers).status_code == 200
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/inventory/{inv_id}/movements", headers=mgr_headers).status_code == 200

        # 3. Owner-only capabilities MUST be denied (403) for manager
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/analytics", headers=mgr_headers).status_code == 403
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/audit-logs", headers=mgr_headers).status_code == 403
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/evaluation-report", headers=mgr_headers).status_code == 403
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/rooms",
                headers=mgr_headers,
                json={"number": "901", "type_id": room_type_id},
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/v1/hotels/{hotel_a_id}/rooms/{room_101_id}",
                headers=mgr_headers,
                json={"number": "999"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/check-out",
                headers=mgr_headers,
                json={"settlement_override": True, "override_reason": "test"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/inventory",
                headers=mgr_headers,
                json={"name": "Tea", "unit": "kg", "quantity": "1.0", "reorder_threshold": "0.5"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/inventory/{inv_id}/adjust",
                headers=mgr_headers,
                json={"delta": "-1.0", "reason": "manual"},
            ).status_code
            == 403
        )
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/knowledge/documents", headers=mgr_headers).status_code == 403
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/agent-runs", headers=mgr_headers).status_code == 403
        assert client.get(f"/api/v1/hotels/{hotel_a_id}/automation/failed-events", headers=mgr_headers).status_code == 403

        # 4. Cross-tenant isolation (404 for Hotel B)
        assert client.get(f"/api/v1/hotels/{hotel_b_id}/rooms", headers=mgr_headers).status_code == 404
        assert client.get(f"/api/v1/hotels/{hotel_b_id}/tasks", headers=mgr_headers).status_code == 404
    finally:
        app.dependency_overrides.clear()
        reset_rate_limiter()
