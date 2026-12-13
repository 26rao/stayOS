from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.billing.models import InvoiceLine, Payment
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import StaffTask
from app.modules.orders.models import MenuItem, Order, OrderItem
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


def _setup_t10_fixture(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Billing", slug="banyan-t10", currency="INR")
        hotel_b = Hotel(name="Other Billing", slug="other-t10", currency="INR")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id, name="Deluxe", capacity=2, nightly_rate_paise=350000
        )
        session.add(rt_a)
        session.flush()

        room_101 = Room(
            hotel_id=hotel_a.id, type_id=rt_a.id, number="101", operational_status="ready"
        )
        room_102 = Room(
            hotel_id=hotel_a.id, type_id=rt_a.id, number="102", operational_status="ready"
        )
        session.add_all([room_101, room_102])
        session.flush()

        guest = Guest(hotel_id=hotel_a.id, name="Devika Menon")
        session.add(guest)
        session.flush()

        today = date(2026, 12, 20)
        res1 = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_101.id,
            arrival_date=today,
            departure_date=today + timedelta(days=2),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=350000,
            booking_reference="STY-T10A",
        )
        res2 = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_102.id,
            arrival_date=today,
            departure_date=today + timedelta(days=1),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=350000,
            booking_reference="STY-T10B",
        )
        session.add_all([res1, res2])
        session.flush()

        stay1 = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res1.id,
            room_id=room_101.id,
            checked_in_at=datetime.now(timezone.utc),
        )
        stay2 = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res2.id,
            room_id=room_102.id,
            checked_in_at=datetime.now(timezone.utc),
        )
        session.add_all([stay1, stay2])
        session.flush()

        guest_token = "guest-t10-token"
        session.add(
            GuestSession(
                hotel_id=hotel_a.id,
                stay_id=stay1.id,
                token_hash=hash_guest_token(guest_token),
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )

        menu_item = MenuItem(
            hotel_id=hotel_a.id, name="Biryani", price_paise=25000, available=True
        )
        session.add(menu_item)
        session.flush()

        # Delivered (billed), preparing (excluded), cancelled (excluded)
        o_deliv = Order(
            hotel_id=hotel_a.id, stay_id=stay1.id, status="delivered", total_paise=25000
        )
        o_prep = Order(
            hotel_id=hotel_a.id, stay_id=stay1.id, status="preparing", total_paise=15000
        )
        o_canc = Order(
            hotel_id=hotel_a.id, stay_id=stay1.id, status="cancelled", total_paise=10000
        )
        session.add_all([o_deliv, o_prep, o_canc])
        session.flush()
        session.add(
            OrderItem(
                hotel_id=hotel_a.id,
                order_id=o_deliv.id,
                menu_item_id=menu_item.id,
                quantity=1,
                unit_price_snapshot=25000,
            )
        )

        owner_a_uid = uuid.uuid4()
        rec_a_uid = uuid.uuid4()
        kitchen_a_uid = uuid.uuid4()
        hk_a_uid = uuid.uuid4()
        owner_b_uid = uuid.uuid4()
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="banyan-t10", auth_user_id=owner_a_uid, role="owner"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t10", auth_user_id=rec_a_uid, role="reception"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t10", auth_user_id=kitchen_a_uid, role="kitchen"
        )
        hk_m = onboard_hotel_member(
            session,
            hotel_slug="banyan-t10",
            auth_user_id=hk_a_uid,
            role="housekeeping",
        )
        onboard_hotel_member(
            session, hotel_slug="other-t10", auth_user_id=owner_b_uid, role="owner"
        )

        return {
            "hotel_a_id": hotel_a.id,
            "room_101_id": room_101.id,
            "stay1_id": stay1.id,
            "stay2_id": stay2.id,
            "res1_id": res1.id,
            "guest_token": guest_token,
            "owner_a_uid": owner_a_uid,
            "rec_a_uid": rec_a_uid,
            "kitchen_a_uid": kitchen_a_uid,
            "hk_membership_id": hk_m.id,
            "owner_b_uid": owner_b_uid,
        }


def test_billing_totals_duplicate_payments_unpaid_checkout_and_session_revocation(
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
    ids = _setup_t10_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        g_hdr = {"Authorization": f"Bearer {ids['guest_token']}"}
        own_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_a_uid']))}"}
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['rec_a_uid']))}"}
        kit_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['kitchen_a_uid']))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_b_uid']))}"}

        # 1. Guest invoice preview aggregates 2 room nights (700000) + 1 delivered order (25000) = 725000
        # Calling twice does not double count
        inv_g1 = client.get("/api/v1/guest/invoice", headers=g_hdr)
        inv_g2 = client.get("/api/v1/guest/invoice", headers=g_hdr)
        assert inv_g1.status_code == 200
        assert inv_g1.json()["total_paise"] == 725000
        assert len(inv_g1.json()["lines"]) == 2
        assert inv_g2.json()["total_paise"] == 725000
        assert len(inv_g2.json()["lines"]) == 2
        inv1_id = inv_g1.json()["id"]

        # 2. Role & cross-tenant checks + draft checkout/payment blocked (409)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
                headers=kit_hdr,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
                headers=oth_hdr,
            ).status_code
            == 404
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
                headers=rec_hdr,
                json={"amount_paise": 100000, "provider_reference": "DRAFT-PAY"},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
                headers=rec_hdr,
            ).status_code
            == 409
        )

        # 3. Finalize invoice -> immutable; re-finalize rejected with 409
        fin = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
            headers=rec_hdr,
        )
        assert fin.status_code == 200
        assert fin.json()["status"] == "finalized"
        assert fin.json()["total_paise"] == 725000
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
                headers=rec_hdr,
            ).status_code
            == 409
        )

        # 4. Unpaid checkout blocked (409); reception override rejected (403)
        unpaid_co = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
            headers=rec_hdr,
        )
        assert unpaid_co.status_code == 409
        assert unpaid_co.json()["code"] == "unpaid_invoice"

        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
                headers=rec_hdr,
                json={"settlement_override": True, "override_reason": "VIP"},
            ).status_code
            == 403
        )

        # 5. Record partial payment, reject duplicate ref (409) & overpayment (400), then settle
        p1 = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
            headers=rec_hdr,
            json={"amount_paise": 300000, "provider_reference": "CASH-001"},
        )
        assert p1.status_code == 200
        assert p1.json()["status"] == "finalized"
        assert p1.json()["balance_due_paise"] == 425000

        # Duplicate provider_reference rejected (409)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
                headers=rec_hdr,
                json={"amount_paise": 100000, "provider_reference": "CASH-001"},
            ).status_code
            == 409
        )
        # Overpayment rejected (400)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
                headers=rec_hdr,
                json={"amount_paise": 500000, "provider_reference": "CASH-OVER"},
            ).status_code
            == 400
        )

        # Settle remaining 425000 -> status becomes paid
        p2 = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
            headers=rec_hdr,
            json={"amount_paise": 425000, "provider_reference": "CASH-002"},
        )
        assert p2.status_code == 200
        assert p2.json()["status"] == "paid"
        assert p2.json()["balance_due_paise"] == 0

        # Duplicate payment after paid rejected (409)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv1_id}/record-payment",
                headers=rec_hdr,
                json={"amount_paise": 1000, "provider_reference": "CASH-003"},
            ).status_code
            == 409
        )

        # 6. Checkout revokes guest session, marks room dirty, creates cleaning task
        co = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
            headers=rec_hdr,
        )
        assert co.status_code == 200
        co_body = co.json()
        assert co_body["sessions_revoked"] == 1
        assert co_body["invoice_status"] == "paid"

        # Double checkout rejected (409)
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/check-out",
                headers=rec_hdr,
            ).status_code
            == 409
        )

        # Guest session immediately revoked -> /guest/me and /guest/invoice return 401
        assert client.get("/api/v1/guest/me", headers=g_hdr).status_code == 401
        assert client.get("/api/v1/guest/invoice", headers=g_hdr).status_code == 401

        with SessionLocal() as session:
            room = session.get(Room, ids["room_101_id"])
            res = session.get(Reservation, ids["res1_id"])
            task = session.get(StaffTask, uuid.UUID(co_body["cleaning_task_id"]))
            assert room is not None and room.operational_status == "dirty"
            assert res is not None and res.status == "checked_out"
            assert task is not None
            assert task.department == "housekeeping"
            assert task.assigned_membership_id == ids["hk_membership_id"]
            assert (
                session.scalar(
                    select(func.count())
                    .select_from(InvoiceLine)
                    .where(InvoiceLine.invoice_id == uuid.UUID(inv1_id))
                )
                == 2
            )

        # 7. Owner override checkout allowed on unpaid finalized stay2
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay2_id']}/finalize-invoice",
                headers=own_hdr,
            ).status_code
            == 200
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay2_id']}/check-out",
                headers=own_hdr,
                json={
                    "settlement_override": True,
                    "override_reason": "Corporate direct bill",
                },
            ).status_code
            == 200
        )
    finally:
        app.dependency_overrides.clear()


def test_razorpay_test_order_and_signed_webhook_verification_and_dedupe(
    migrated_test_engine, monkeypatch
) -> None:
    priv, pub = _generate_rsa_keypair()
    fake_jwk = SimpleNamespace(
        get_signing_key_from_jwt=lambda _tok: SimpleNamespace(key=pub)
    )
    test_settings = Settings(
        supabase_url="https://demo.supabase.co",
        supabase_jwt_audience="authenticated",
        razorpay_webhook_secret="test-rzp-webhook-secret",
    )
    monkeypatch.setattr(
        "app.modules.auth.dependencies.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, test_settings, jwk_client=fake_jwk),
    )
    monkeypatch.setattr("app.modules.billing.router.get_settings", lambda: test_settings)

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    ids = _setup_t10_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['rec_a_uid']))}"}

        fin = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/finalize-invoice",
            headers=rec_hdr,
        )
        assert fin.status_code == 200
        inv_id = fin.json()["id"]

        order_res = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/invoices/{inv_id}/razorpay-order",
            headers=rec_hdr,
        )
        assert order_res.status_code == 200
        rzp_order_id = order_res.json()["provider_order_id"]

        def _sign(body: bytes) -> str:
            return hmac.new(
                b"test-rzp-webhook-secret", body, hashlib.sha256
            ).hexdigest()

        # 1. Invalid signature rejected (401)
        bad_body = json.dumps(
            {
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_test_1",
                            "order_id": rzp_order_id,
                            "amount": 725000,
                            "currency": "INR",
                        }
                    }
                }
            }
        ).encode("utf-8")
        assert (
            client.post(
                "/api/v1/webhooks/razorpay",
                content=bad_body,
                headers={
                    "X-Razorpay-Signature": "deadbeef",
                    "X-Razorpay-Event-Id": "evt_1",
                },
            ).status_code
            == 401
        )

        # 2. Amount mismatch rejected (400)
        mismatch_body = json.dumps(
            {
                "payload": {
                    "payment": {
                        "entity": {
                            "id": "pay_test_1",
                            "order_id": rzp_order_id,
                            "amount": 100,
                            "currency": "INR",
                        }
                    }
                }
            }
        ).encode("utf-8")
        assert (
            client.post(
                "/api/v1/webhooks/razorpay",
                content=mismatch_body,
                headers={
                    "X-Razorpay-Signature": _sign(mismatch_body),
                    "X-Razorpay-Event-Id": "evt_mismatch",
                },
            ).status_code
            == 400
        )

        # 3. Valid signed webhook marks payment captured & invoice paid; duplicate event_id ignored
        ok_res = client.post(
            "/api/v1/webhooks/razorpay",
            content=bad_body,
            headers={
                "X-Razorpay-Signature": _sign(bad_body),
                "X-Razorpay-Event-Id": "evt_ok_1",
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json() == {"status": "processed"}

        dup_res = client.post(
            "/api/v1/webhooks/razorpay",
            content=bad_body,
            headers={
                "X-Razorpay-Signature": _sign(bad_body),
                "X-Razorpay-Event-Id": "evt_ok_1",
            },
        )
        assert dup_res.status_code == 200
        assert dup_res.json() == {"status": "duplicate_ignored"}

        inv_check = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/stays/{ids['stay1_id']}/invoice",
            headers=rec_hdr,
        )
        assert inv_check.status_code == 200
        assert inv_check.json()["status"] == "paid"
        assert inv_check.json()["paid_paise"] == 725000
        assert (
            len(inv_check.json()["payments"]) == 1
        )
    finally:
        app.dependency_overrides.clear()
