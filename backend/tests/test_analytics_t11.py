from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.modules.analytics.models import AuditLog, FeedbackToken
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import StaffTask
from app.modules.orders.models import InventoryItem, MenuItem, Order, OrderItem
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


def _setup_t11_fixture(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        hotel_a = Hotel(
            name="Banyan Analytics",
            slug="banyan-analytics",
            timezone="Asia/Kolkata",
            currency="INR",
        )
        hotel_b = Hotel(
            name="Zero Rooms Hotel",
            slug="zero-rooms-hotel",
            timezone="Asia/Kolkata",
            currency="INR",
        )
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_std = RoomType(
            hotel_id=hotel_a.id,
            name="Standard",
            capacity=2,
            nightly_rate_paise=300000,
        )
        rt_deluxe = RoomType(
            hotel_id=hotel_a.id,
            name="Deluxe",
            capacity=2,
            nightly_rate_paise=400000,
        )
        session.add_all([rt_std, rt_deluxe])
        session.flush()

        r101 = Room(
            hotel_id=hotel_a.id,
            type_id=rt_std.id,
            number="101",
            operational_status="ready",
        )
        r102 = Room(
            hotel_id=hotel_a.id,
            type_id=rt_deluxe.id,
            number="102",
            operational_status="dirty",
        )
        r103 = Room(
            hotel_id=hotel_a.id,
            type_id=rt_std.id,
            number="103",
            operational_status="out_of_service",
        )
        session.add_all([r101, r102, r103])
        session.flush()

        owner_a_uid = uuid.uuid4()
        kitchen_a_uid = uuid.uuid4()
        rec_a_uid = uuid.uuid4()
        owner_b_uid = uuid.uuid4()

        session.flush()
        onboard_hotel_member(
            session, hotel_slug="banyan-analytics", auth_user_id=owner_a_uid, role="owner"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-analytics", auth_user_id=kitchen_a_uid, role="kitchen"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-analytics", auth_user_id=rec_a_uid, role="reception"
        )
        onboard_hotel_member(
            session, hotel_slug="zero-rooms-hotel", auth_user_id=owner_b_uid, role="owner"
        )

        guest1 = Guest(hotel_id=hotel_a.id, name="Asha Rao", email="asha@example.com")
        guest2 = Guest(hotel_id=hotel_a.id, name="Rohan Mehta", email="rohan@example.com")
        guest3 = Guest(hotel_id=hotel_a.id, name="Cancelled Guest", email=None)
        session.add_all([guest1, guest2, guest3])
        session.flush()

        # Window tested: 2026-11-10 .. 2026-11-13 (4 nights)
        # Sellable rooms: r101 (ready) + r102 (dirty) = 2 -> 8 sellable room-nights
        # res1 (checked_in -> will checkout): Nov 10..12 = 2 nights @ 300000 = 600000
        # res2 (confirmed, straddles window): Nov 12..15 -> Nov 12, Nov 13 inside = 2 nights @ 400000 = 800000
        # res3 (cancelled): Nov 10..12 -> excluded!
        res1 = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest1.id,
            room_id=r101.id,
            arrival_date=date(2026, 11, 10),
            departure_date=date(2026, 11, 12),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=300000,
            booking_reference="ANA-101",
            created_at=datetime(2026, 11, 9, 19, tzinfo=timezone.utc),
        )
        res2 = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest2.id,
            room_id=r102.id,
            arrival_date=date(2026, 11, 12),
            departure_date=date(2026, 11, 15),
            guests_count=2,
            status="confirmed",
            nightly_rate_snapshot=400000,
            booking_reference="ANA-102",
            created_at=datetime(2026, 11, 11, 19, tzinfo=timezone.utc),
        )
        res3 = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest3.id,
            room_id=r102.id,
            arrival_date=date(2026, 11, 10),
            departure_date=date(2026, 11, 12),
            guests_count=1,
            status="cancelled",
            nightly_rate_snapshot=400000,
            booking_reference="ANA-CXL",
            created_at=datetime(2026, 11, 9, 22, tzinfo=timezone.utc),
        )
        session.add_all([res1, res2, res3])
        session.flush()

        now_utc = datetime(2026, 11, 10, 8, 0, tzinfo=timezone.utc)
        stay1 = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res1.id,
            room_id=r101.id,
            checked_in_at=now_utc,
        )
        session.add(stay1)
        session.flush()

        raw_guest_tok = "t11-guest-secret"
        session.add(
            GuestSession(
                hotel_id=hotel_a.id,
                stay_id=stay1.id,
                token_hash=hash_guest_token(raw_guest_tok),
                exchanged_at=now_utc,
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )

        # Active stay for feedback rejection check
        res_active = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest2.id,
            room_id=r102.id,
            arrival_date=date(2026, 11, 15),
            departure_date=date(2026, 11, 16),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=400000,
            booking_reference="ANA-ACT",
        )
        session.add(res_active)
        session.flush()
        stay2 = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res_active.id,
            room_id=r102.id,
            checked_in_at=now_utc,
        )
        session.add(stay2)
        session.flush()

        # F&B order (delivered in window: 2026-11-11 local time) + one non-delivered ignored
        menu_item = MenuItem(
            hotel_id=hotel_a.id,
            name="Masala Chai",
            price_paise=12500,
            available=True,
        )
        session.add(menu_item)
        session.flush()

        o_delivered = Order(
            hotel_id=hotel_a.id,
            stay_id=stay1.id,
            status="delivered",
            total_paise=25000,
        )
        o_placed = Order(
            hotel_id=hotel_a.id,
            stay_id=stay1.id,
            status="placed",
            total_paise=99000,
        )
        session.add_all([o_delivered, o_placed])
        session.flush()
        session.execute(
            text("UPDATE orders SET created_at = :ts WHERE id IN (:id1, :id2)"),
            {
                "ts": datetime(2026, 11, 11, 10, 0, tzinfo=timezone.utc),
                "id1": o_delivered.id,
                "id2": o_placed.id,
            },
        )
        session.add(
            OrderItem(
                hotel_id=hotel_a.id,
                order_id=o_delivered.id,
                menu_item_id=menu_item.id,
                quantity=2,
                unit_price_snapshot=12500,
            )
        )

        # Tasks in window with deterministic response (120s, 240s -> avg 180s) & completion (600s -> avg 600s)
        t1_created = datetime(2026, 11, 11, 9, 0, tzinfo=timezone.utc)
        t1 = StaffTask(
            hotel_id=hotel_a.id,
            room_id=r101.id,
            department="housekeeping",
            title="Deliver towels",
            status="completed",
            due_at=t1_created + timedelta(hours=1),
            accepted_at=t1_created + timedelta(seconds=120),
            completed_at=t1_created + timedelta(seconds=600),
        )
        t2 = StaffTask(
            hotel_id=hotel_a.id,
            room_id=r102.id,
            department="maintenance",
            title="Inspect AC",
            status="in_progress",
            due_at=t1_created + timedelta(hours=1),
            accepted_at=t1_created + timedelta(seconds=240),
            completed_at=None,
        )
        session.add_all([t1, t2])
        session.flush()
        session.execute(
            text("UPDATE staff_tasks SET created_at = :ts WHERE id IN (:id1, :id2)"),
            {"ts": t1_created, "id1": t1.id, "id2": t2.id},
        )

        # Low stock inventory fixture
        inv_low = InventoryItem(
            hotel_id=hotel_a.id,
            name="Bath Soap",
            unit="bars",
            quantity=Decimal("2.000"),
            reorder_threshold=Decimal("5.000"),
        )
        inv_ok = InventoryItem(
            hotel_id=hotel_a.id,
            name="Mineral Water",
            unit="bottles",
            quantity=Decimal("20.000"),
            reorder_threshold=Decimal("5.000"),
        )
        session.add_all([inv_low, inv_ok])
        session.commit()

        return {
            "hotel_a_id": hotel_a.id,
            "hotel_b_id": hotel_b.id,
            "owner_a_uid": owner_a_uid,
            "kitchen_a_uid": kitchen_a_uid,
            "rec_a_uid": rec_a_uid,
            "owner_b_uid": owner_b_uid,
            "stay1_id": stay1.id,
            "stay2_id": stay2.id,
        }


def test_owner_inventory_crud_adjustments_audit_and_rbac(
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
    ids = _setup_t11_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        own_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_a_uid']))}"}
        kit_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['kitchen_a_uid']))}"}
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['rec_a_uid']))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_b_uid']))}"}

        # 1. RBAC: kitchen/reception cannot mutate inventory; cross-tenant isolated
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory",
                headers=kit_hdr,
                json={"name": "Coffee", "unit": "kg", "quantity": "5", "reorder_threshold": "2"},
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory", headers=rec_hdr
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory", headers=oth_hdr
            ).status_code
            == 404
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/audit-logs", headers=kit_hdr
            ).status_code
            == 403
        )

        # 2. Owner creates inventory item + duplicate rejected (409)
        create_res = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory",
            headers=own_hdr,
            json={"name": "Coffee Beans", "unit": "kg", "quantity": "10.000", "reorder_threshold": "3.000"},
        )
        assert create_res.status_code == 201
        item_id = create_res.json()["id"]
        assert create_res.json()["is_low_stock"] is False

        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory",
                headers=own_hdr,
                json={"name": "Coffee Beans", "unit": "kg", "quantity": "1", "reorder_threshold": "1"},
            ).status_code
            == 409
        )

        # 3. Update threshold/unit
        upd_res = client.patch(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}",
            headers=own_hdr,
            json={"reorder_threshold": "4.000"},
        )
        assert upd_res.status_code == 200
        assert Decimal(upd_res.json()["reorder_threshold"]) == Decimal("4.000")

        # 4. Adjust stock with Idempotency-Key + reject negative stock + conflict on key reuse
        adj_res = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}/adjust",
            headers={**own_hdr, "Idempotency-Key": "adj-coffee-1"},
            json={"delta": "-8.000", "reason": "manual_adjustment", "note": "Spoilage audit"},
        )
        assert adj_res.status_code == 200
        assert Decimal(adj_res.json()["quantity"]) == Decimal("2.000")
        assert adj_res.json()["is_low_stock"] is True

        # Replay with same Idempotency-Key does not double-subtract
        replay_res = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}/adjust",
            headers={**own_hdr, "Idempotency-Key": "adj-coffee-1"},
            json={"delta": "-8.000", "reason": "manual_adjustment", "note": "Spoilage audit"},
        )
        assert replay_res.status_code == 200
        assert Decimal(replay_res.json()["quantity"]) == Decimal("2.000")

        # Different payload with same Idempotency-Key -> 409
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}/adjust",
                headers={**own_hdr, "Idempotency-Key": "adj-coffee-1"},
                json={"delta": "-1.000", "reason": "manual_adjustment"},
            ).status_code
            == 409
        )

        # Negative stock rejected (400)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}/adjust",
                headers=own_hdr,
                json={"delta": "-5.000", "reason": "manual_adjustment"},
            ).status_code
            == 400
        )

        # Movements history recorded initial restock + adjustment (2 total)
        movs = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}/movements",
            headers=kit_hdr,
        )
        assert movs.status_code == 200
        assert movs.json()["total"] == 2

        # Deleting item with movement history returns 409; deleting unused 0-qty item succeeds
        assert (
            client.delete(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{item_id}",
                headers=own_hdr,
            ).status_code
            == 409
        )
        unused_res = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/inventory",
            headers=own_hdr,
            json={"name": "Unused Napkins", "unit": "packs", "quantity": "0", "reorder_threshold": "1"},
        )
        assert unused_res.status_code == 201
        unused_id = unused_res.json()["id"]
        assert (
            client.delete(
                f"/api/v1/hotels/{ids['hotel_a_id']}/inventory/{unused_id}",
                headers=own_hdr,
            ).status_code
            == 200
        )

        # 5. Audit logs contain created, updated, adjusted, deleted actions
        audit_res = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/audit-logs?entity_type=inventory_item",
            headers=own_hdr,
        )
        assert audit_res.status_code == 200
        actions = {row["action"] for row in audit_res.json()["items"]}
        assert {
            "inventory.created",
            "inventory.updated",
            "inventory.adjusted",
            "inventory.deleted",
        }.issubset(actions)
    finally:
        app.dependency_overrides.clear()


def test_post_checkout_feedback_token_lifecycle_and_owner_analytics_kpis(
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
    ids = _setup_t11_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        own_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_a_uid']))}"}
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['rec_a_uid']))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_b_uid']))}"}

        # 1. Feedback link rejected while stay is not checked out (409)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay2_id']}/feedback-link",
                headers=rec_hdr,
            ).status_code
            == 409
        )

        # 2. Checkout stay1 with owner override -> emits feedback_token + audit log
        fin = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
            headers=own_hdr,
        )
        assert fin.status_code == 200

        co = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
            headers=own_hdr,
            json={"settlement_override": True, "override_reason": "Corporate direct bill"},
        )
        assert co.status_code == 200
        feedback_token = co.json()["feedback_token"]
        assert feedback_token

        # 3. Invalid & expired feedback token checks
        assert (
            client.get("/api/v1/public/feedback?token=unknown-token-value").status_code
            == 401
        )
        # Issue an explicitly expired token in DB and verify 401
        expired_raw = "expired-feedback-tok-123"
        with SessionLocal() as session:
            session.add(
                FeedbackToken(
                    hotel_id=ids["hotel_a_id"],
                    stay_id=ids["stay1_id"],
                    token_hash=hash_guest_token(expired_raw),
                    expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                )
            )
            session.commit()
        assert (
            client.get(f"/api/v1/public/feedback?token={expired_raw}").status_code
            == 401
        )

        # 4. Valid feedback context + submission + duplicate submission rejected (409)
        ctx_res = client.get(f"/api/v1/public/feedback?token={feedback_token}")
        assert ctx_res.status_code == 200
        assert ctx_res.json()["hotel_name"] == "Banyan Analytics"
        assert ctx_res.json()["room_number"] == "101"

        sub_res = client.post(
            "/api/v1/public/feedback",
            json={"token": feedback_token, "rating": 5, "comment": "Very clean room!"},
        )
        assert sub_res.status_code == 201
        assert sub_res.json()["rating"] == 5

        assert (
            client.post(
                "/api/v1/public/feedback",
                json={"token": feedback_token, "rating": 4, "comment": "Second try"},
            ).status_code
            == 409
        )

        # Backdate feedback timestamp into our 2026-11-10..2026-11-13 fixture window
        with SessionLocal() as session:
            session.execute(
                text("UPDATE feedbacks SET created_at = :ts WHERE stay_id = :sid"),
                {
                    "ts": datetime(2026, 11, 12, 12, 0, tzinfo=timezone.utc),
                    "sid": ids["stay1_id"],
                },
            )
            # Verify audit log captured billing override
            override_log = session.scalar(
                select(AuditLog).where(
                    AuditLog.hotel_id == ids["hotel_a_id"],
                    AuditLog.action == "billing.checkout_override",
                )
            )
            assert override_log is not None
            session.commit()

        # 5. Owner analytics matches exact SQL fixture calculations
        # Window: 2026-11-10 .. 2026-11-13 (4 nights)
        # Sellable rooms: 2 (r101 + r102; r103 out_of_service excluded) => 8 sellable room-nights
        # Occupied/sold room-nights: 2 + 2 = 4 (res3 cancelled excluded)
        # Room revenue: (2 * 300000) + (2 * 400000) = 1,400,000 paise
        # Occupancy = 4 / 8 = 0.5; ADR = 1,400,000 / 4 = 350,000.0; RevPAR = 1,400,000 / 8 = 175,000.0
        # Room service revenue (delivered only) = 25000 paise
        # Tasks: 2 total, 1 completed, avg_response = (120+240)/2 = 180.0s, avg_completion = 600.0s
        # Ratings: 1 response, average = 5.0; Low stock: 1 item (Bath Soap)
        kpi_res = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/analytics?start_date=2026-11-10&end_date=2026-11-13",
            headers=own_hdr,
        )
        assert kpi_res.status_code == 200
        kpi = kpi_res.json()
        assert kpi["total_rooms"] == 3
        assert kpi["sellable_rooms"] == 2
        assert kpi["window_nights"] == 4
        assert kpi["sellable_room_nights"] == 8
        assert kpi["occupied_room_nights"] == 4
        assert kpi["sold_room_nights"] == 4
        assert kpi["cancelled_bookings_excluded"] == 1
        assert kpi["room_revenue_paise"] == 1400000
        assert kpi["room_service_revenue_paise"] == 25000
        assert kpi["occupancy_rate"] == 0.5
        assert kpi["adr_paise"] == 350000.0
        assert kpi["revpar_paise"] == 175000.0
        assert kpi["total_tasks"] == 2
        assert kpi["completed_tasks"] == 1
        assert kpi["avg_task_response_seconds"] == 180.0
        assert kpi["avg_task_completion_seconds"] == 600.0
        assert kpi["feedback_count"] == 1
        assert kpi["average_rating"] == 5.0
        assert kpi["low_stock_count"] == 1
        assert kpi["low_stock_items"][0]["name"] == "Bath Soap"
        assert kpi["booking_trend"] == [
            {"date": "2026-11-10", "bookings": 2, "cancelled": 1},
            {"date": "2026-11-12", "bookings": 1, "cancelled": 0},
        ]
        assert kpi["department_performance"] == [
            {"department": "housekeeping", "tasks": 1, "completed": 1, "avg_response_seconds": 120.0},
            {"department": "maintenance", "tasks": 1, "completed": 0, "avg_response_seconds": 240.0},
        ]

        # 6. Zero-denominator & validation checks:
        # Empty booking window -> sold_room_nights=0 => adr_paise is None
        empty_kpi = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/analytics?start_date=2026-01-01&end_date=2026-01-03",
            headers=own_hdr,
        )
        assert empty_kpi.status_code == 200
        assert empty_kpi.json()["occupied_room_nights"] == 0
        assert empty_kpi.json()["booking_trend"] == []
        assert empty_kpi.json()["department_performance"] == []
        assert empty_kpi.json()["adr_paise"] is None
        assert empty_kpi.json()["occupancy_rate"] == 0.0
        assert empty_kpi.json()["revpar_paise"] == 0.0

        # Hotel B with 0 sellable rooms -> occupancy_rate, adr_paise, revpar_paise all None
        zero_rooms_kpi = client.get(
            f"/api/v1/hotels/{ids['hotel_b_id']}/analytics?start_date=2026-12-10&end_date=2026-12-13",
            headers=oth_hdr,
        )
        assert zero_rooms_kpi.status_code == 200
        assert zero_rooms_kpi.json()["sellable_room_nights"] == 0
        assert zero_rooms_kpi.json()["occupancy_rate"] is None
        assert zero_rooms_kpi.json()["adr_paise"] is None
        assert zero_rooms_kpi.json()["revpar_paise"] is None

        # Invalid date range, RBAC (reception forbidden), cross-tenant isolation
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/analytics?start_date=2026-12-15&end_date=2026-12-10",
                headers=own_hdr,
            ).status_code
            == 400
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/analytics?start_date=2026-12-10&end_date=2026-12-13",
                headers=rec_hdr,
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/analytics?start_date=2026-12-10&end_date=2026-12-13",
                headers=oth_hdr,
            ).status_code
            == 404
        )
    finally:
        app.dependency_overrides.clear()
