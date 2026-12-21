from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.logging import RedactingJsonFormatter
from app.core.security import CSRF_COOKIE_NAME, reset_rate_limiter
from app.db.session import get_db
from app.main import app
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.dependencies import GUEST_SESSION_COOKIE_NAME
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.service import hash_guest_token
from scripts.backup_restore_drill import run_backup_restore_drill
from scripts.load_test import run_concurrency_load_test
from scripts.secret_scan import scan_tracked_files


def _seed_hardening_fixture(SessionLocal):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        hotel = Hotel(
            name="Hardening Courtyard",
            slug="hardening-demo",
            timezone="Asia/Kolkata",
            currency="INR",
        )
        session.add(hotel)
        session.flush()

        rt = RoomType(
            hotel_id=hotel.id, name="Standard", capacity=2, nightly_rate_paise=300000
        )
        session.add(rt)
        session.flush()

        room = Room(
            hotel_id=hotel.id, type_id=rt.id, number="101", operational_status="ready"
        )
        session.add(room)
        session.flush()

        guest = Guest(hotel_id=hotel.id, name="Hardening Guest")
        session.add(guest)
        session.flush()

        res = Reservation(
            hotel_id=hotel.id,
            guest_id=guest.id,
            room_id=room.id,
            arrival_date=today - timedelta(days=1),
            departure_date=today + timedelta(days=2),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=300000,
            booking_reference="HRD-101",
        )
        session.add(res)
        session.flush()

        now_utc = datetime.now(timezone.utc)
        stay = Stay(
            hotel_id=hotel.id,
            reservation_id=res.id,
            room_id=room.id,
            checked_in_at=now_utc,
        )
        session.add(stay)
        session.flush()

        raw_code = "EXCH-HARDEN-123"
        session.add(
            GuestSession(
                hotel_id=hotel.id,
                stay_id=stay.id,
                exchange_code_hash=hash_guest_token(raw_code),
                expires_at=now_utc + timedelta(days=2),
            )
        )
        session.commit()
        return {"exchange_code": raw_code, "hotel_slug": hotel.slug}


def test_log_keeps_generated_request_uuid_searchable() -> None:
    formatter = RedactingJsonFormatter()
    record = logging.LogRecord("stayos.guest_access", logging.INFO, __file__, 1, "Guest access rejected", (), None)
    record.request_id = "20495784-8123-4bef-9b32-461abcdef089"
    assert json.loads(formatter.format(record))["request_id"] == record.request_id
    record.request_id = "+91-9876543210"
    assert json.loads(formatter.format(record))["request_id"] == "[PHONE]"


def test_security_headers_redacted_logs_cors_rate_limits_and_csrf(
    migrated_test_engine, monkeypatch
) -> None:
    # 1. Redacted structured logging scrubs credentials, JWTs, emails, and phones
    fmt = RedactingJsonFormatter()
    record = logging.LogRecord(
        name="stayos.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Failed login for guest@example.com phone +91-9876543210 Bearer abc.def.ghi postgresql://user:secretpw@db.example.com:5432/postgres",
        args=(),
        exc_info=None,
    )
    record.request_id = "req-test-1"
    formatted = json.loads(fmt.format(record))
    assert formatted["request_id"] == "req-test-1"
    assert "guest@example.com" not in formatted["message"]
    assert "9876543210" not in formatted["message"]
    assert "abc.def.ghi" not in formatted["message"]
    assert "secretpw" not in formatted["message"]
    assert "[EMAIL]" in formatted["message"]
    assert "[REDACTED_TOKEN]" in formatted["message"]

    # 2. Secret scan across tracked repository files
    assert scan_tracked_files() == []

    # 3. Configure tight rate limits & production-like cookie flag in isolated test settings
    test_settings = Settings(
        app_env="production",
        cors_origins=["http://localhost:3000", "*"],
        frontend_base_url="http://localhost:3000",
        rate_limit_enabled=True,
        rate_limit_public_per_minute=2,
        rate_limit_auth_per_minute=2,
        rate_limit_ai_per_minute=1,
        max_request_body_bytes=4096,
        rag_provider="fake",
        agent_provider="fake",
    )
    assert test_settings.effective_cors_origins == ["http://localhost:3000"]
    monkeypatch.setattr("app.core.security.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.modules.stays.router.get_settings", lambda: test_settings)
    monkeypatch.setattr("app.core.security.time.time", lambda: 1_760_000_010.0)
    reset_rate_limiter(test_settings.normalized_redis_url)

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    ids = _seed_hardening_fixture(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)

        # Security headers + Request ID propagation
        h_res = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
        assert h_res.status_code == 200
        assert h_res.headers["X-Request-ID"] == "trace-abc-123"
        assert h_res.headers["X-Content-Type-Options"] == "nosniff"
        assert h_res.headers["X-Frame-Options"] == "DENY"

        # CORS allowlist: allowed origin accepted, arbitrary origin rejected
        cors_ok = client.options(
            "/api/v1/public/hardening-demo/availability",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert cors_ok.headers.get("access-control-allow-origin") == "http://localhost:3000"

        cors_bad = client.options(
            "/api/v1/public/hardening-demo/availability",
            headers={
                "Origin": "https://evil.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert "access-control-allow-origin" not in cors_bad.headers

        # Request body limit (> 4096 bytes) rejected with 413
        big_res = client.post(
            "/api/v1/public/hardening-demo/assistant/messages",
            headers={"Content-Length": "10000"},
            json={"message": "x" * 5000},
        )
        assert big_res.status_code == 413
        assert big_res.json()["code"] == "payload_too_large"

        # Cookie exchange issues Secure + HttpOnly session cookie and CSRF cookie
        exch = client.post(
            "/api/v1/guest/session/exchange",
            json={
                "credential": ids["exchange_code"],
                "hotel_slug": "hardening-demo",
                "room_number": "101",
            },
        )
        assert exch.status_code == 200
        csrf_token = exch.json()["csrf_token"]
        assert csrf_token
        set_cookie_hdr = " ".join(exch.headers.get_list("set-cookie")).lower()
        assert GUEST_SESSION_COOKIE_NAME in set_cookie_hdr
        assert "httponly" in set_cookie_hdr
        assert "secure" in set_cookie_hdr
        assert CSRF_COOKIE_NAME in set_cookie_hdr

        # Cookie-authenticated mutation WITHOUT X-CSRF-Token rejected (403)
        cookie_client = TestClient(app)
        cookie_client.cookies.set(GUEST_SESSION_COOKIE_NAME, exch.json()["session_token"])
        cookie_client.cookies.set(CSRF_COOKIE_NAME, csrf_token)

        no_csrf = cookie_client.post(
            "/api/v1/guest/requests",
            json={"category": "towels", "description": "Need towels"},
        )
        assert no_csrf.status_code == 403
        assert no_csrf.json()["code"] == "csrf_invalid"

        # Bad cross-site Origin rejected (403)
        bad_origin = cookie_client.post(
            "/api/v1/guest/requests",
            headers={
                "X-CSRF-Token": csrf_token,
                "Origin": "https://evil.example.com",
            },
            json={"category": "towels", "description": "Need towels"},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["code"] == "csrf_invalid_origin"

        # Valid CSRF token + allowed Origin succeeds (201)
        ok_csrf = cookie_client.post(
            "/api/v1/guest/requests",
            headers={
                "X-CSRF-Token": csrf_token,
                "Origin": "http://localhost:3000",
            },
            json={"category": "towels", "description": "Need towels"},
        )
        assert ok_csrf.status_code == 201

        # Rate limits across public, auth, and AI buckets return 429 + Retry-After
        arrival = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=2)
        departure = arrival + timedelta(days=2)
        avail_url = f"/api/v1/public/hardening-demo/availability?arrival={arrival}&departure={departure}&guests=1"
        assert client.get(avail_url).status_code == 200
        assert client.get(avail_url).status_code == 200
        rl_pub = client.get(avail_url)
        assert rl_pub.status_code == 429
        assert rl_pub.json()["code"] == "rate_limit_exceeded"
        assert "Retry-After" in rl_pub.headers

        # Auth bucket (1 call used by exchange above -> 2nd succeeds, 3rd returns 429)
        assert client.get("/api/v1/me").status_code == 401
        assert client.get("/api/v1/me").status_code == 429

        # AI bucket (limit=1 -> 1st succeeds, 2nd returns 429)
        ai_hdr = {"Authorization": f"Bearer {exch.json()['session_token']}"}
        assert (
            client.post(
                "/api/v1/guest/assistant/messages",
                headers=ai_hdr,
                json={"message": "Hello"},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/guest/assistant/messages",
                headers=ai_hdr,
                json={"message": "Hello again"},
            ).status_code
            == 429
        )
    finally:
        reset_rate_limiter()
        app.dependency_overrides.clear()


def test_backup_restore_drill_and_concurrency_load(migrated_test_engine) -> None:
    drill = run_backup_restore_drill(migrated_test_engine)
    assert drill["checksum_match"] is True
    assert drill["counts_match"] is True
    assert drill["rows_restored"] >= 8

    load_metrics = run_concurrency_load_test(migrated_test_engine, concurrency=6)
    assert load_metrics["server_5xx_errors"] == 0
    assert load_metrics["overlapping_booking_winners"] == 1
    assert load_metrics["stock_limited_orders_placed"] == 3
    assert load_metrics["remaining_stock"] == 0.0
    assert load_metrics["availability_200_count"] == 6
    assert load_metrics["concierge_200_count"] == 6
