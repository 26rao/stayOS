from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import jwt
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Response
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.core.connections import build_db_engine
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.router import _utc_cookie_expires
from app.modules.stays.schemas import GuestSessionExchangeOut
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


def test_checkin_room_qr_privacy_and_guest_session_lifecycle(
    migrated_test_engine, monkeypatch
) -> None:
    t05_db_engine = migrated_test_engine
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

    fixed_today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    monkeypatch.setattr("app.modules.stays.service._hotel_today", lambda _tz: fixed_today)

    SessionLocal = sessionmaker(
        bind=t05_db_engine, autoflush=False, expire_on_commit=False
    )

    reception_id = uuid.uuid4()
    kitchen_id = uuid.uuid4()
    owner_b_id = uuid.uuid4()

    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Stays", slug="banyan-t05")
        hotel_b = Hotel(name="Other Hotel", slug="other-t05")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id,
            name="Deluxe",
            capacity=2,
            nightly_rate_paise=450000,
        )
        session.add(rt_a)
        session.flush()

        room_ready = Room(
            hotel_id=hotel_a.id, type_id=rt_a.id, number="203", operational_status="ready"
        )
        room_dirty = Room(
            hotel_id=hotel_a.id, type_id=rt_a.id, number="204", operational_status="dirty"
        )
        session.add_all([room_ready, room_dirty])
        session.flush()

        guest = Guest(hotel_id=hotel_a.id, name="Meera Nair", email="meera@example.com")
        session.add(guest)
        session.flush()

        res_ready = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_ready.id,
            arrival_date=fixed_today,
            departure_date=fixed_today + timedelta(days=2),
            guests_count=2,
            status="confirmed",
            nightly_rate_snapshot=450000,
            booking_reference="STY-T05READY",
        )
        res_dirty = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_dirty.id,
            arrival_date=fixed_today,
            departure_date=fixed_today + timedelta(days=2),
            guests_count=1,
            status="confirmed",
            nightly_rate_snapshot=450000,
            booking_reference="STY-T05DIRTY",
        )
        res_future = Reservation(
            hotel_id=hotel_a.id,
            guest_id=guest.id,
            room_id=room_ready.id,
            arrival_date=fixed_today + timedelta(days=5),
            departure_date=fixed_today + timedelta(days=7),
            guests_count=1,
            status="confirmed",
            nightly_rate_snapshot=450000,
            booking_reference="STY-T05FUTURE",
        )
        previous = Reservation(
            hotel_id=hotel_a.id, guest_id=guest.id, room_id=room_ready.id,
            arrival_date=fixed_today - timedelta(days=1), departure_date=fixed_today,
            guests_count=1, status="checked_in", nightly_rate_snapshot=450000,
            booking_reference="STY-T05TURNOVER",
        )
        session.add_all([res_ready, res_dirty, res_future, previous])
        session.flush()
        previous_stay = Stay(
            hotel_id=hotel_a.id, reservation_id=previous.id, room_id=room_ready.id,
            checked_in_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
        session.add(previous_stay)
        session.commit()

        onboard_hotel_member(
            session, hotel_slug="banyan-t05", auth_user_id=reception_id, role="reception"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t05", auth_user_id=kitchen_id, role="kitchen"
        )
        onboard_hotel_member(
            session, hotel_slug="other-t05", auth_user_id=owner_b_id, role="owner"
        )

        hotel_a_id = hotel_a.id
        room_ready_id = room_ready.id
        res_ready_id = res_ready.id
        res_dirty_id = res_dirty.id
        res_future_id = res_future.id
        previous_id = previous.id
        previous_stay_id = previous_stay.id

    def _override_db():
        s = SessionLocal()
        try:
            # Force Postgres session timezone to Etc/UTC so psycopg returns ZoneInfo('Etc/UTC')
            # identically to Linux CI containers, catching usegmt cookie bugs on Windows too.
            s.execute(text("SET TIME ZONE 'Etc/UTC'"))
            yield s
        finally:
            try:
                s.rollback()
                s.execute(text("SET TIME ZONE 'UTC'"))
            finally:
                s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app, base_url="https://testserver")
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(reception_id))}"}
        kit_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(kitchen_id))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(owner_b_id))}"}

        # 1. Room QR contains only static room URL (no secret, no guest PII)
        qr_res = client.get(
            f"/api/v1/hotels/{hotel_a_id}/rooms/{room_ready_id}/qr",
            headers=rec_hdr,
        )
        assert qr_res.status_code == 200
        qr_body = qr_res.json()
        assert qr_body["access_url"].endswith("/guest/access?hotel=banyan-t05&room=203")
        assert "<svg" in qr_body["svg"]
        assert "Meera" not in qr_body["access_url"]
        assert "STY-T05READY" not in qr_body["access_url"]

        # Public room access-info exposes only hotel_name/slug/room_number
        info_res = client.get("/api/v1/public/banyan-t05/rooms/203/access-info")
        assert info_res.status_code == 200
        assert info_res.json() == {
            "hotel_name": "Banyan Stays",
            "hotel_slug": "banyan-t05",
            "room_number": "203",
        }

        # Room QR alone cannot access private guest records
        assert client.get("/api/v1/guest/me").status_code == 401
        assert (
            client.post(
                "/api/v1/guest/session/exchange",
                json={"credential": "203", "hotel_slug": "banyan-t05", "room_number": "203"},
            ).status_code
            == 401
        )

        # 2. Check-in authorization & policy checks
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/reservations/{res_ready_id}/check-in",
                headers=kit_hdr,
            ).status_code
            == 403
        )
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/reservations/{res_ready_id}/check-in",
                headers=oth_hdr,
            ).status_code
            == 404
        )
        # Dirty room rejected
        dirty_ci = client.post(
            f"/api/v1/hotels/{hotel_a_id}/reservations/{res_dirty_id}/check-in",
            headers=rec_hdr,
        )
        assert dirty_ci.status_code == 409
        assert dirty_ci.json()["code"] == "room_not_ready"

        # Future reservation rejected
        future_ci = client.post(
            f"/api/v1/hotels/{hotel_a_id}/reservations/{res_future_id}/check-in",
            headers=rec_hdr,
        )
        assert future_ci.status_code == 409
        assert future_ci.json()["code"] == "invalid_check_in_date"

        desk_path = f"/api/v1/hotels/{hotel_a_id}/reservations"
        desk = client.get(desk_path, headers=rec_hdr)
        assert desk.status_code == 200
        eligible = {row["booking_reference"]: row["check_in_eligibility"] for row in desk.json()["items"]}
        assert eligible["STY-T05READY"] == "room_occupied"
        assert eligible["STY-T05DIRTY"] == "cleaning_required"
        assert eligible["STY-T05FUTURE"] == "arrival_not_reached"
        assert client.get(desk_path, headers=kit_hdr).status_code == 403
        assert client.get(desk_path, headers=oth_hdr).status_code == 404

        ci_path = f"{desk_path}/{res_ready_id}/check-in"
        occupied = client.post(ci_path, headers=rec_hdr)
        assert occupied.status_code == 409
        assert occupied.json()["code"] == "room_occupied"
        with SessionLocal() as session:
            session.get(Stay, previous_stay_id).checked_out_at = datetime.now(timezone.utc)
            session.get(Reservation, previous_id).status = "checked_out"
            session.get(Room, room_ready_id).operational_status = "dirty"
            session.commit()
        assert client.post(ci_path, headers=rec_hdr).json()["code"] == "room_not_ready"
        with SessionLocal() as session:
            session.get(Room, room_ready_id).operational_status = "ready"
            session.commit()

        # Valid check-in succeeds
        ci = client.post(
            f"/api/v1/hotels/{hotel_a_id}/reservations/{res_ready_id}/check-in",
            headers=rec_hdr,
        )
        assert ci.status_code == 201
        stay_id = ci.json()["id"]
        assert ci.json()["room_number"] == "203"

        # Double check-in rejected with 409
        assert (
            client.post(
                f"/api/v1/hotels/{hotel_a_id}/reservations/{res_ready_id}/check-in",
                headers=rec_hdr,
            ).status_code
            == 409
        )

        # 3. Issue guest credential & verify hashed storage
        issued = client.post(
            f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/guest-session",
            headers=rec_hdr,
            json={"ttl_minutes": 30},
        )
        assert issued.status_code == 201
        cred = issued.json()["credential"]
        gs_id = uuid.UUID(issued.json()["guest_session_id"])

        # Rendering the room QR again must leave the freshly issued code untouched.
        rendered_again = client.get(f"/api/v1/hotels/{hotel_a_id}/rooms/{room_ready_id}/qr", headers=rec_hdr)
        assert rendered_again.status_code == 200
        assert rendered_again.json()["access_url"] == issued.json()["access_url"]

        with SessionLocal() as session:
            gs_row = session.get(GuestSession, gs_id)
            assert gs_row is not None
            assert gs_row.exchange_code_hash == hash_guest_token(cred)
            assert gs_row.revoked_at is None
            assert gs_row.exchange_code_hash != cred
            assert gs_row.token_hash is None

        # Raw unexchanged credential cannot access /guest/me directly
        assert (
            client.get(
                "/api/v1/guest/me", headers={"Authorization": f"Bearer {cred}"}
            ).status_code
            == 401
        )

        replaced = client.post(f"/api/v1/hotels/{hotel_a_id}/stays/{stay_id}/guest-session", headers=rec_hdr)
        assert replaced.status_code == 201
        assert client.post("/api/v1/guest/session/exchange", json={"credential": cred}).status_code == 401
        cred = replaced.json()["credential"]
        gs_id = uuid.UUID(replaced.json()["guest_session_id"])

        # Preparing the response can fail before the client receives its session.
        # Keep the original credential usable if the exchange transaction rolls back.
        def fail_cookie(*args, **kwargs):
            raise RuntimeError("synthetic cookie serialization failure")

        with monkeypatch.context() as cookie_failure:
            cookie_failure.setattr(Response, "set_cookie", fail_cookie)
            with pytest.raises(RuntimeError, match="synthetic cookie serialization failure"):
                client.post("/api/v1/guest/session/exchange", json={"credential": cred})
        with SessionLocal() as session:
            row = session.get(GuestSession, gs_id)
            assert row.exchange_code_hash == hash_guest_token(cred)
            assert row.exchanged_at is None and row.token_hash is None

        # Wrong room QR context fails exchange
        assert (
            client.post(
                "/api/v1/guest/session/exchange",
                json={"credential": cred, "hotel_slug": "banyan-t05", "room_number": "204"},
            ).status_code
            == 401
        )

        # Valid exchange issues session_token + HttpOnly cookie and invalidates exchange code
        ex = client.post(
            "/api/v1/guest/session/exchange",
            json={"credential": cred, "hotel_slug": "banyan-t05", "room_number": "203"},
        )
        assert ex.status_code == 200
        session_token = ex.json()["session_token"]
        assert "stayos_guest_session" in ex.cookies

        # Replay of one-time credential fails
        assert (
            client.post(
                "/api/v1/guest/session/exchange",
                json={"credential": cred},
            ).status_code
            == 401
        )

        # Verify token stored hashed only
        with SessionLocal() as session:
            gs_row = session.get(GuestSession, gs_id)
            assert gs_row is not None
            assert gs_row.exchange_code_hash is None
            assert gs_row.token_hash == hash_guest_token(session_token)
            assert gs_row.token_hash != session_token

        # /guest/me succeeds via Bearer AND via cookie
        me_bearer = client.get(
            "/api/v1/guest/me",
            headers={"Authorization": f"Bearer {session_token}"},
        )
        assert me_bearer.status_code == 200
        assert me_bearer.json()["guest_name"] == "Meera Nair"
        assert me_bearer.json()["room_number"] == "203"

        assert client.get("/api/v1/guest/me").status_code == 200
        assert client.delete("/api/v1/guest/session").status_code == 403
        logout = client.delete(
            "/api/v1/guest/session",
            headers={"Authorization": f"Bearer {session_token}"},
        )
        assert logout.status_code == 204
        assert client.get("/api/v1/guest/me").status_code == 401
        assert client.get("/api/v1/guest/me", headers={"Authorization": f"Bearer {session_token}"}).status_code == 401

        # 4. Expired session rejected (401)
        with SessionLocal() as session:
            gs_row = session.get(GuestSession, gs_id)
            assert gs_row is not None
            gs_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
            gs_row.revoked_at = None
            session.commit()

        assert (
            client.get(
                "/api/v1/guest/me",
                headers={"Authorization": f"Bearer {session_token}"},
            ).status_code
            == 401
        )

        # 5. Revoked session rejected (401)
        with SessionLocal() as session:
            gs_row = session.get(GuestSession, gs_id)
            assert gs_row is not None
            gs_row.expires_at = datetime.now(timezone.utc) + timedelta(hours=2)
            gs_row.revoked_at = datetime.now(timezone.utc)
            session.commit()

        assert (
            client.get(
                "/api/v1/guest/me",
                headers={"Authorization": f"Bearer {session_token}"},
            ).status_code
            == 401
        )

        # 6. Checked-out stay also rejects otherwise non-revoked session (401)
        with SessionLocal() as session:
            gs_row = session.get(GuestSession, gs_id)
            stay_row = session.get(Stay, uuid.UUID(stay_id))
            assert gs_row is not None and stay_row is not None
            gs_row.revoked_at = None
            stay_row.checked_out_at = datetime.now(timezone.utc)
            session.commit()

        assert (
            client.get(
                "/api/v1/guest/me",
                headers={"Authorization": f"Bearer {session_token}"},
            ).status_code
            == 401
        )
    finally:
        app.dependency_overrides.clear()


def test_cookie_expires_normalization_accepts_zoneinfo_etc_utc_and_non_utc() -> None:
    """Regression: Starlette set_cookie(..., usegmt=True) rejects ZoneInfo('Etc/UTC')."""
    base_utc = datetime(2026, 12, 20, 18, 29, 59, tzinfo=timezone.utc)
    variants = [
        base_utc,
        base_utc.astimezone(ZoneInfo("Etc/UTC")),
        base_utc.astimezone(ZoneInfo("Asia/Kolkata")),
        base_utc.replace(tzinfo=None),
    ]
    for dt in variants:
        normalized = _utc_cookie_expires(dt)
        assert normalized.tzinfo is timezone.utc
        assert int(normalized.timestamp()) == int(base_utc.timestamp())

        resp = Response()
        resp.set_cookie(
            key="stayos_guest_session",
            value="tok",
            httponly=True,
            samesite="lax",
            expires=normalized,
            path="/",
        )
        hdr = resp.headers.get("set-cookie", "")
        assert "expires=Sun, 20 Dec 2026 18:29:59 GMT" in hdr


def test_guest_session_exchange_handles_zoneinfo_etc_utc_from_db(monkeypatch) -> None:
    """End-to-end route regression when exchange_guest_credential returns ZoneInfo('Etc/UTC')."""
    etc_expiry = datetime(2026, 12, 21, 18, 29, 59, tzinfo=ZoneInfo("Etc/UTC"))
    fake_out = GuestSessionExchangeOut(
        session_token="opaque-session-tok",
        expires_at=etc_expiry,
        stay_id=uuid.uuid4(),
        hotel_id=uuid.uuid4(),
        hotel_name="Banyan Demo",
        room_number="203",
    )
    monkeypatch.setattr(
        "app.modules.stays.router.exchange_guest_credential",
        lambda *_args, **_kwargs: (fake_out, "opaque-session-tok"),
    )
    monkeypatch.setattr(
        "app.modules.stays.router.get_settings",
        lambda: Settings(app_env="production", rate_limit_enabled=False),
    )
    monkeypatch.setattr(
        "app.core.security.get_settings",
        lambda: Settings(app_env="production", rate_limit_enabled=False),
    )
    app.dependency_overrides[get_db] = lambda: SimpleNamespace(commit=lambda: None)
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/guest/session/exchange",
            json={"credential": "cred-zoneinfo", "hotel_slug": "banyan", "room_number": "203"},
        )
        assert res.status_code == 200
        set_cookies = res.headers.get_list("set-cookie")
        assert len(set_cookies) == 2
        for hdr in set_cookies:
            assert "Mon, 21 Dec 2026 18:29:59 GMT" in hdr
            assert "Secure" in hdr
            assert "SameSite=lax" in hdr
        assert any("stayos_guest_session=" in h and "HttpOnly" in h for h in set_cookies)
        assert any("stayos_csrf_token=" in h and "HttpOnly" not in h for h in set_cookies)
    finally:
        app.dependency_overrides.clear()
