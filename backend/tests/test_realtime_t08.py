from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.core.connections import build_redis_client
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem, MenuItem, Recipe
from app.modules.realtime.models import OutboxEvent
from app.modules.realtime.publisher import publish_pending_outbox_events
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


def _setup_t08_fixture(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Realtime", slug="banyan-t08")
        hotel_b = Hotel(name="Other Realtime", slug="other-t08")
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

        guest = Guest(
            hotel_id=hotel_a.id,
            name="Secret Guest Name",
            email="secret.guest@example.com",
            phone="+919999999999",
        )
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
            booking_reference="STY-T08LIVE",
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

        guest_token = "guest-ws-secret-t08"
        session.add(
            GuestSession(
                hotel_id=hotel_a.id,
                stay_id=stay.id,
                token_hash=hash_guest_token(guest_token),
                expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            )
        )

        inv_item = InventoryItem(
            hotel_id=hotel_a.id,
            name="Coffee Beans",
            unit="kg",
            quantity=Decimal("2.000"),
            reorder_threshold=Decimal("0.500"),
        )
        menu_item = MenuItem(
            hotel_id=hotel_a.id, name="Filter Coffee", price_paise=12000, available=True
        )
        session.add_all([inv_item, menu_item])
        session.flush()
        session.add(
            Recipe(
                hotel_id=hotel_a.id,
                menu_item_id=menu_item.id,
                inventory_item_id=inv_item.id,
                quantity_per_item=Decimal("0.100"),
            )
        )

        owner_a_uid = uuid.uuid4()
        kitchen_a_uid = uuid.uuid4()
        owner_b_uid = uuid.uuid4()
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="banyan-t08", auth_user_id=owner_a_uid, role="owner"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t08", auth_user_id=kitchen_a_uid, role="kitchen"
        )
        onboard_hotel_member(
            session, hotel_slug="other-t08", auth_user_id=owner_b_uid, role="owner"
        )

        return {
            "hotel_a_id": hotel_a.id,
            "hotel_b_id": hotel_b.id,
            "room_a_id": room_a.id,
            "stay_id": stay.id,
            "guest_token": guest_token,
            "menu_item_id": menu_item.id,
            "owner_a_uid": owner_a_uid,
            "kitchen_a_uid": kitchen_a_uid,
            "owner_b_uid": owner_b_uid,
        }


def test_guest_websocket_ticket_is_single_use_and_rechecks_session(monkeypatch) -> None:
    from app.core.errors import AppError
    from app.modules.realtime import router as realtime
    from app.modules.stays.dependencies import get_current_guest
    from app.modules.stays.service import hash_guest_token

    origin = "https://guest.example"
    settings = Settings(redis_url="redis://127.0.0.1:6379", frontend_base_url=origin)
    guest = SimpleNamespace(stay_id=uuid.uuid4())
    active = True
    entries = {}

    class TicketStore:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def set(self, key, value, *, ex):
            assert ex == 30
            assert value == hash_guest_token("synthetic-session-token")
            entries[key] = value

        async def getdel(self, key):
            return entries.pop(key, None)

    def authorize(_db, session_hash):
        assert session_hash == hash_guest_token("synthetic-session-token")
        if not active:
            raise AppError(401, "unauthenticated", "Guest session expired or revoked")
        return guest

    async def stream(websocket, channel, reauthorize):
        assert reauthorize().stay_id == guest.stay_id
        await websocket.send_json({"channel": channel})

    monkeypatch.setattr(realtime, "get_settings", lambda: settings)
    monkeypatch.setattr(realtime, "build_async_redis_client", lambda _url: TicketStore())
    monkeypatch.setattr(realtime, "resolve_active_guest_session_by_hash", authorize)
    monkeypatch.setattr(realtime, "_stream_channel", stream)
    monkeypatch.setitem(app.dependency_overrides, get_current_guest, lambda: guest)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: iter((None,)))

    client = TestClient(app)
    assert client.post("/api/v1/guest/realtime-ticket").status_code == 401
    auth = {"Authorization": "Bearer synthetic-session-token"}
    issued = client.post("/api/v1/guest/realtime-ticket", headers=auth)
    assert issued.status_code == 200
    protocols = [realtime.GUEST_WS_PROTOCOL, issued.json()["ticket"]]
    with pytest.raises(WebSocketDisconnect) as invalid_origin:
        with client.websocket_connect("/api/v1/ws/guest", subprotocols=protocols):
            pass
    assert invalid_origin.value.code == 4401

    with client.websocket_connect("/api/v1/ws/guest", headers={"Origin": origin}, subprotocols=protocols) as guest_ws:
        assert guest_ws.accepted_subprotocol == realtime.GUEST_WS_PROTOCOL
        assert str(guest.stay_id) in guest_ws.receive_json()["channel"]
    with pytest.raises(WebSocketDisconnect) as replay:
        with client.websocket_connect("/api/v1/ws/guest", headers={"Origin": origin}, subprotocols=protocols):
            pass
    assert replay.value.code == 4401

    ticket = client.post("/api/v1/guest/realtime-ticket", headers=auth).json()["ticket"]
    active = False
    with pytest.raises(WebSocketDisconnect) as revoked:
        with client.websocket_connect(
            "/api/v1/ws/guest", headers={"Origin": origin}, subprotocols=[realtime.GUEST_WS_PROTOCOL, ticket],
        ):
            pass
    assert revoked.value.code == 4401


def test_outbox_atomicity_payload_privacy_worker_backoff_and_websocket_sync(
    migrated_test_engine, monkeypatch
) -> None:
    settings = get_settings()
    if not settings.normalized_redis_url:
        pytest.skip("REDIS_URL is not configured")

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
    monkeypatch.setattr(
        "app.modules.realtime.router.verify_jwt_token",
        lambda token: decode_supabase_jwt(token, test_settings, jwk_client=fake_jwk),
    )

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    ids = _setup_t08_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    redis_client = build_redis_client(settings.normalized_redis_url)
    try:
        client = TestClient(app)
        g_hdr = {"Authorization": f"Bearer {ids['guest_token']}"}
        kit_jwt = _make_jwt(priv, sub=str(ids["kitchen_a_uid"]))
        own_b_jwt = _make_jwt(priv, sub=str(ids["owner_b_uid"]))

        # 1. Failed mutation (insufficient stock) emits zero outbox events
        fail_order = client.post(
            "/api/v1/guest/orders",
            headers=g_hdr,
            json={"items": [{"menu_item_id": str(ids["menu_item_id"]), "quantity": 50}]},
        )
        assert fail_order.status_code == 409
        with SessionLocal() as session:
            assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 0

        # 2. Cross-tenant & unauthenticated WebSocket subscriptions rejected
        with pytest.raises(WebSocketDisconnect) as exc_unauth:
            with client.websocket_connect(f"/api/v1/ws/hotels/{ids['hotel_a_id']}"):
                pass
        assert exc_unauth.value.code == 4401

        with pytest.raises(WebSocketDisconnect) as exc_cross:
            with client.websocket_connect(
                f"/api/v1/ws/hotels/{ids['hotel_a_id']}?token={own_b_jwt}"
            ):
                pass
        assert exc_cross.value.code == 4404

        with pytest.raises(WebSocketDisconnect) as exc_guest_unauth:
            with client.websocket_connect("/api/v1/ws/guest?token=bad-token"):
                pass
        assert exc_guest_unauth.value.code == 4401

        origin = {"Origin": settings.frontend_base_url}
        issued = client.post("/api/v1/guest/realtime-ticket", headers=g_hdr)
        assert issued.status_code == 200
        guest_protocols = ["stayos-guest-v1", issued.json()["ticket"]]
        with pytest.raises(WebSocketDisconnect) as invalid_origin:
            with client.websocket_connect(
                "/api/v1/ws/guest", headers={"Origin": "https://unapproved.invalid"}, subprotocols=guest_protocols,
            ):
                pass
        assert invalid_origin.value.code == 4401

        # 3. Two authenticated WebSocket sessions (staff + guest) receive committed Redis events
        with (
            client.websocket_connect(
                f"/api/v1/ws/hotels/{ids['hotel_a_id']}?token={kit_jwt}"
            ) as staff_ws,
            client.websocket_connect(
                "/api/v1/ws/guest", headers=origin, subprotocols=guest_protocols,
            ) as guest_ws,
        ):
            assert guest_ws.accepted_subprotocol == "stayos-guest-v1"
            with pytest.raises(WebSocketDisconnect) as replay:
                with client.websocket_connect("/api/v1/ws/guest", headers=origin, subprotocols=guest_protocols):
                    pass
            assert replay.value.code == 4401
            # Ping/pong sanity check
            staff_ws.send_text("ping")
            assert staff_ws.receive_text() == "pong"

            # Guest places order -> outbox persisted, NOT yet processed until worker publishes
            order_res = client.post(
                "/api/v1/guest/orders",
                headers={**g_hdr, "Idempotency-Key": "ws-order-1"},
                json={"items": [{"menu_item_id": str(ids["menu_item_id"]), "quantity": 1}]},
            )
            assert order_res.status_code == 201
            order_id = order_res.json()["id"]

            # Simulated Redis failure increments attempts & keeps processed_at NULL
            class _FailingRedis:
                def publish(self, *_args):
                    raise ConnectionError("redis down")

            with SessionLocal() as session:
                assert publish_pending_outbox_events(session, _FailingRedis()) == 0
                ev = session.scalar(select(OutboxEvent))
                assert ev is not None
                assert ev.processed_at is None
                assert ev.attempts == 1
                assert ev.last_error is not None and ev.last_error.startswith("ConnectionError")
                # Reset next_attempt_at so worker publishes immediately
                ev.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
                # Verify payload contains zero PII/sensitive data and exact contract keys
                assert set(ev.payload.keys()) == {
                    "event_id",
                    "type",
                    "entity_id",
                    "version",
                    "occurred_at",
                }
                serialized = json.dumps(ev.payload)
                assert "Secret Guest Name" not in serialized
                assert "secret.guest@example.com" not in serialized
                assert "12000" not in serialized
                session.commit()

            # Worker publishes committed event to Upstash Redis -> both WS sessions receive it
            with SessionLocal() as session:
                assert publish_pending_outbox_events(session, redis_client) == 1

            staff_msg = json.loads(staff_ws.receive_text())
            guest_msg = json.loads(guest_ws.receive_text())
            assert staff_msg["type"] == "order.placed"
            assert staff_msg["entity_id"] == order_id
            assert staff_msg["version"] == 1
            assert guest_msg == staff_msg

            # Kitchen transitions order -> worker publishes version 2 -> Guest WS updates without refresh
            tr_res = client.post(
                f"/api/v1/hotels/{ids['hotel_a_id']}/orders/{order_id}/transition",
                headers={"Authorization": f"Bearer {kit_jwt}"},
                json={"target_status": "accepted"},
            )
            assert tr_res.status_code == 200

            with SessionLocal() as session:
                assert publish_pending_outbox_events(session, redis_client) == 1

            staff_msg_2 = json.loads(staff_ws.receive_text())
            guest_msg_2 = json.loads(guest_ws.receive_text())
            assert staff_msg_2["type"] == "order.transitioned"
            assert staff_msg_2["entity_id"] == order_id
            assert staff_msg_2["version"] == 2
            assert guest_msg_2 == staff_msg_2

        # 4. Reconnect test: create task while disconnected, publish, then reconnect and refetch + receive new events
        req_res = client.post(
            "/api/v1/guest/requests",
            headers=g_hdr,
            json={"category": "towels", "description": "Extra towel please"},
        )
        assert req_res.status_code == 201
        with SessionLocal() as session:
            assert publish_pending_outbox_events(session, redis_client) == 1

        # Reconnect staff WebSocket and refetch authorized snapshot + receive next live event
        with client.websocket_connect(
            f"/api/v1/ws/hotels/{ids['hotel_a_id']}?token={kit_jwt}"
        ) as reconnected_ws:
            snapshot = client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/tasks",
                headers={"Authorization": f"Bearer {kit_jwt}"},
            )
            assert snapshot.status_code == 200
            assert snapshot.json()["total"] == 1

            # New booking triggers live event on reconnected socket
            bk = client.post(
                "/api/v1/public/banyan-t08/reservations",
                headers={"Idempotency-Key": "ws-book-1"},
                json={
                    "room_id": str(ids["room_a_id"]),
                    "arrival_date": "2027-03-01",
                    "departure_date": "2027-03-03",
                    "guests": 1,
                    "guest_name": "Another Guest",
                },
            )
            assert bk.status_code == 201
            with SessionLocal() as session:
                assert publish_pending_outbox_events(session, redis_client) == 1
            reconn_msg = json.loads(reconnected_ws.receive_text())
            assert reconn_msg["type"] == "reservation.created"
            assert reconn_msg["entity_id"] == bk.json()["id"]
            assert "Another Guest" not in json.dumps(reconn_msg)
    finally:
        redis_client.close()
        app.dependency_overrides.clear()
