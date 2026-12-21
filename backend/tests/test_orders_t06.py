from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.connections import build_db_engine
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import (
    InventoryItem,
    InventoryMovement,
    MenuItem,
    Order,
    Recipe,
)
from app.modules.orders.schemas import GuestOrderCreate, OrderItemRequest
from app.modules.orders.service import list_hotel_menu, place_guest_order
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


def _setup_t06_fixture(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Orders", slug="banyan-t06")
        hotel_b = Hotel(name="Other Orders", slug="other-t06")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id, name="Standard", capacity=2, nightly_rate_paise=350000
        )
        session.add(rt_a)
        session.flush()

        room_a = Room(hotel_id=hotel_a.id, type_id=rt_a.id, number="101")
        session.add(room_a)
        session.flush()

        guest = Guest(hotel_id=hotel_a.id, name="Rohan Verma")
        session.add(guest)
        session.flush()

        today = date(2026, 12, 20)
        res = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_a.id,
            arrival_date=today,
            departure_date=today + timedelta(days=2),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=350000,
            booking_reference="STY-T06STAY",
        )
        session.add(res)
        session.flush()

        stay = Stay(
            hotel_id=hotel_a.id,
            reservation_id=res.id,
            room_id=room_a.id,
            checked_in_at=datetime.now(timezone.utc),
        )
        session.add(stay)
        session.flush()

        guest_token = "guest-session-secret-t06"
        gs = GuestSession(
            hotel_id=hotel_a.id,
            stay_id=stay.id,
            token_hash=hash_guest_token(guest_token),
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
        )
        session.add(gs)

        inv_bread = InventoryItem(
            hotel_id=hotel_a.id,
            name="Bread",
            unit="pcs",
            quantity=Decimal("4.000"),
            reorder_threshold=Decimal("1.000"),
        )
        inv_cheese = InventoryItem(
            hotel_id=hotel_a.id,
            name="Cheese",
            unit="slices",
            quantity=Decimal("3.000"),
            reorder_threshold=Decimal("1.000"),
        )
        session.add_all([inv_bread, inv_cheese])
        session.flush()

        menu_sandwich = MenuItem(
            hotel_id=hotel_a.id,
            name="Cheese Sandwich",
            price_paise=25000,
            available=True,
        )
        menu_unavailable = MenuItem(
            hotel_id=hotel_a.id,
            name="Seasonal Soup",
            price_paise=15000,
            available=False,
        )
        menu_b = MenuItem(
            hotel_id=hotel_b.id,
            name="Hotel B Dish",
            price_paise=50000,
            available=True,
        )
        session.add_all([menu_sandwich, menu_unavailable, menu_b])
        session.flush()

        # 1 Sandwich needs 2 Bread + 1 Cheese
        session.add_all(
            [
                Recipe(
                    hotel_id=hotel_a.id,
                    menu_item_id=menu_sandwich.id,
                    inventory_item_id=inv_bread.id,
                    quantity_per_item=Decimal("2.000"),
                ),
                Recipe(
                    hotel_id=hotel_a.id,
                    menu_item_id=menu_sandwich.id,
                    inventory_item_id=inv_cheese.id,
                    quantity_per_item=Decimal("1.000"),
                ),
            ]
        )

        kitchen_id = uuid.uuid4()
        housekeeping_id = uuid.uuid4()
        owner_b_id = uuid.uuid4()
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="banyan-t06", auth_user_id=kitchen_id, role="kitchen"
        )
        onboard_hotel_member(
            session,
            hotel_slug="banyan-t06",
            auth_user_id=housekeeping_id,
            role="housekeeping",
        )
        onboard_hotel_member(
            session, hotel_slug="other-t06", auth_user_id=owner_b_id, role="owner"
        )

        return {
            "hotel_a_id": hotel_a.id,
            "stay_id": stay.id,
            "guest_token": guest_token,
            "inv_bread_id": inv_bread.id,
            "inv_cheese_id": inv_cheese.id,
            "menu_sandwich_id": menu_sandwich.id,
            "menu_unavailable_id": menu_unavailable.id,
            "menu_b_id": menu_b.id,
            "kitchen_id": kitchen_id,
            "housekeeping_id": housekeeping_id,
            "owner_b_id": owner_b_id,
        }


def test_room_service_validation_stock_idempotency_and_state_machine(
    migrated_test_engine, monkeypatch
) -> None:
    t06_db_engine = migrated_test_engine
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
        bind=t06_db_engine, autoflush=False, expire_on_commit=False
    )
    ids = _setup_t06_fixture(SessionLocal)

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
        kit_hdr = {
            "Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['kitchen_id']))}"
        }
        hk_hdr = {
            "Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['housekeeping_id']))}"
        }
        oth_hdr = {
            "Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_b_id']))}"
        }

        # 1. Menu returns hotel A items only
        menu_res = client.get("/api/v1/guest/menu", headers=g_hdr)
        assert menu_res.status_code == 200
        assert {m["name"] for m in menu_res.json()["items"]} == {
            "Cheese Sandwich",
            "Seasonal Soup",
        }

        # 2. Invalid quantity rejected (422)
        assert (
            client.post(
                "/api/v1/guest/orders",
                headers=g_hdr,
                json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 0}]},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/v1/guest/orders",
                headers=g_hdr,
                json={"items": []},
            ).status_code
            == 422
        )

        # 3. Unavailable item rejected (409) and cross-tenant item rejected (404)
        unavail = client.post(
            "/api/v1/guest/orders",
            headers=g_hdr,
            json={"items": [{"menu_item_id": str(ids["menu_unavailable_id"]), "quantity": 1}]},
        )
        assert unavail.status_code == 409
        assert unavail.json()["code"] == "menu_item_unavailable"

        assert (
            client.post(
                "/api/v1/guest/orders",
                headers=g_hdr,
                json={"items": [{"menu_item_id": str(ids["menu_b_id"]), "quantity": 1}]},
            ).status_code
            == 404
        )

        # 4. Insufficient stock rejected atomically (Bread=4 allows max 2 sandwiches; 3 fails)
        insuff = client.post(
            "/api/v1/guest/orders",
            headers=g_hdr,
            json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 3}]},
        )
        assert insuff.status_code == 409
        assert insuff.json()["code"] == "insufficient_stock"

        with SessionLocal() as session:
            assert session.get(InventoryItem, ids["inv_bread_id"]).quantity == Decimal("4.000")
            assert session.scalar(select(func.count()).select_from(Order)) == 0

        # 5. Valid order + duplicate submission idempotency + price snapshot immutability
        o1 = client.post(
            "/api/v1/guest/orders",
            headers={**g_hdr, "Idempotency-Key": "order-1"},
            json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 1}]},
        )
        assert o1.status_code == 201
        order_1_id = o1.json()["id"]
        assert o1.json()["total_paise"] == 25000
        assert o1.json()["status"] == "placed"

        # Retry with same key -> 200 replay, stock deducted only once (Bread: 4 -> 2, Cheese: 3 -> 2)
        o1_retry = client.post(
            "/api/v1/guest/orders",
            headers={**g_hdr, "Idempotency-Key": "order-1"},
            json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 1}]},
        )
        assert o1_retry.status_code == 200
        assert o1_retry.json()["id"] == order_1_id

        # Same key with different payload -> 409
        assert (
            client.post(
                "/api/v1/guest/orders",
                headers={**g_hdr, "Idempotency-Key": "order-1"},
                json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 2}]},
            ).status_code
            == 409
        )

        with SessionLocal() as session:
            assert session.get(InventoryItem, ids["inv_bread_id"]).quantity == Decimal("2.000")
            assert session.get(InventoryItem, ids["inv_cheese_id"]).quantity == Decimal("2.000")
            # Change menu price -> existing order snapshot remains 25000
            m = session.get(MenuItem, ids["menu_sandwich_id"])
            m.price_paise = 35000
            session.commit()

        guest_orders = client.get("/api/v1/guest/orders", headers=g_hdr)
        assert guest_orders.status_code == 200
        assert guest_orders.json()["items"][0]["total_paise"] == 25000

        # A full page of older closed orders used to hide the new Placed order.
        with SessionLocal() as session:
            current = session.get(Order, uuid.UUID(order_1_id))
            session.add_all([
                Order(hotel_id=current.hotel_id, stay_id=current.stay_id, status="delivered",
                      total_paise=15000, created_at=current.created_at - timedelta(minutes=i + 1))
                for i in range(100)
            ])
            session.commit()

        kitchen_orders = f"/api/v1/hotels/{ids['hotel_a_id']}/orders"
        old_page = client.get(kitchen_orders, headers=kit_hdr, params={"limit": 100}).json()
        assert old_page["total"] == 101 and all(row["id"] != order_1_id for row in old_page["items"])
        active = client.get(kitchen_orders, headers=kit_hdr, params={"scope": "active"})
        assert active.status_code == 200 and active.json()["total"] == 1
        assert [row["id"] for row in active.json()["items"]] == [order_1_id]
        assert client.get(kitchen_orders, headers=oth_hdr, params={"scope": "active"}).status_code == 404

        # 6. Transitions, permissions, invalid transitions, and cancellation stock restoration
        # Housekeeping cannot transition (403); Hotel B owner gets 404
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_1_id}/transition",
                headers=hk_hdr,
                json={"target_status": "accepted"},
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_1_id}/transition",
                headers=oth_hdr,
                json={"target_status": "accepted"},
            ).status_code
            == 404
        )

        # Invalid jump placed -> ready rejected with 409
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_1_id}/transition",
                headers=kit_hdr,
                json={"target_status": "ready"},
            ).status_code
            == 409
        )

        # Valid chain: placed -> accepted -> preparing -> ready -> delivered
        for nxt in ("accepted", "preparing", "ready", "delivered"):
            tr = client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_1_id}/transition",
                headers=kit_hdr,
                json={"target_status": nxt},
            )
            assert tr.status_code == 200
            assert tr.json()["status"] == nxt
            # Cannot cancel once preparing/ready/delivered
            if nxt != "accepted":
                assert (
                    client.post(
                        f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_1_id}/transition",
                        headers=kit_hdr,
                        json={"target_status": "cancelled"},
                    ).status_code
                    == 409
                )

        assert client.get(kitchen_orders, headers=kit_hdr, params={"scope": "active"}).json()["total"] == 0
        history = client.get(kitchen_orders, headers=kit_hdr, params={"scope": "history", "limit": 1})
        assert history.status_code == 200 and history.json()["total"] == 101
        assert history.json()["items"][0]["id"] == order_1_id

        # Place second order and cancel while 'accepted' -> restores stock exactly once
        o2 = client.post(
            "/api/v1/guest/orders",
            headers={**g_hdr, "Idempotency-Key": "order-2"},
            json={"items": [{"menu_item_id": str(ids["menu_sandwich_id"]), "quantity": 1}]},
        )
        assert o2.status_code == 201
        o2_id = o2.json()["id"]
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{o2_id}/transition",
                headers=kit_hdr,
                json={"target_status": "accepted"},
            ).status_code
            == 200
        )
        cancel_o2 = client.post(
            f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{o2_id}/transition",
            headers=kit_hdr,
            json={"target_status": "cancelled"},
        )
        assert cancel_o2.status_code == 200
        assert cancel_o2.json()["status"] == "cancelled"

        # Second cancel rejected with 409; stock restored back to Bread=2, Cheese=2
        assert (
            client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{o2_id}/transition",
                headers=kit_hdr,
                json={"target_status": "cancelled"},
            ).status_code
            == 409
        )
        with SessionLocal() as session:
            assert session.get(InventoryItem, ids["inv_bread_id"]).quantity == Decimal("2.000")
            assert session.get(InventoryItem, ids["inv_cheese_id"]).quantity == Decimal("2.000")
            restore_count = session.scalar(
                select(func.count())
                .select_from(InventoryMovement)
                .where(
                    InventoryMovement.source_id == uuid.UUID(o2_id),
                    InventoryMovement.reason == "order_cancel_restore",
                )
            )
            assert restore_count == 2  # 1 per ingredient
    finally:
        app.dependency_overrides.clear()


def test_concurrent_order_stock_locking_never_goes_negative(
    migrated_test_engine,
) -> None:
    t06_db_engine = migrated_test_engine
    SessionLocal = sessionmaker(
        bind=t06_db_engine, autoflush=False, expire_on_commit=False
    )
    ids = _setup_t06_fixture(SessionLocal)

    # Set Bread=2 (only enough for 1 sandwich), race two concurrent 1-sandwich orders
    with SessionLocal() as session:
        bread = session.get(InventoryItem, ids["inv_bread_id"])
        assert bread is not None
        bread.quantity = Decimal("2.000")
        session.commit()

    barrier = threading.Barrier(2)

    def worker(idx: int) -> str:
        with SessionLocal() as session:
            barrier.wait(timeout=15)
            try:
                place_guest_order(
                    session,
                    hotel_id=ids["hotel_a_id"],
                    stay_id=ids["stay_id"],
                    payload=GuestOrderCreate(
                        items=[
                            OrderItemRequest(
                                menu_item_id=ids["menu_sandwich_id"], quantity=1
                            )
                        ]
                    ),
                    idempotency_key=f"conc-order-{idx}",
                )
                return "placed"
            except AppError as exc:
                assert exc.status_code == 409
                assert exc.code == "insufficient_stock"
                return "insufficient"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(worker, [1, 2]))

    assert sorted(outcomes) == ["insufficient", "placed"]
    with SessionLocal() as session:
        bread = session.get(InventoryItem, ids["inv_bread_id"])
        assert bread is not None and bread.quantity == Decimal("0.000")
        menu = list_hotel_menu(session, hotel_id=ids["hotel_a_id"])
        assert not next(item for item in menu.items if item.id == ids["menu_sandwich_id"]).available
