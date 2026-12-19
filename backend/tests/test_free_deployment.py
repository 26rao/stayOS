from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import yaml
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.security import CSRF_COOKIE_NAME, _allowed_origin, reset_rate_limiter
from app.db.session import get_db
from app.main import app
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.stays.dependencies import GUEST_SESSION_COOKIE_NAME
from app.modules.stays.schemas import GuestSessionExchangeOut
from app.modules.stays.service import generate_room_qr

_REPO_ROOT = Path(__file__).resolve().parents[2]


def test_render_free_and_production_manifests_valid() -> None:
    free_cfg = yaml.safe_load((_REPO_ROOT / "render.yaml").read_text(encoding="utf-8"))
    services = free_cfg["services"]
    assert len(services) == 1
    api = services[0]
    assert api["type"] == "web"
    assert api["plan"] == "free"
    assert api["rootDir"] == "backend"
    assert "--host 0.0.0.0 --port $PORT" in api["startCommand"]
    assert "alembic upgrade head" in api["startCommand"]
    assert api["healthCheckPath"] == "/health/ready"

    env_map = {item["key"]: item for item in api["envVars"]}
    assert env_map["APP_ENV"]["value"] == "production"
    assert env_map["RAG_EMBEDDING_PROVIDER"]["value"] == "fastembed"
    assert env_map["AUTOMATION_SCHEDULER"]["value"] == "qstash"
    assert env_map["OUTBOX_INLINE_PUBLISH"]["value"] == "true"
    assert env_map["COOKIE_SAMESITE"]["value"] == "auto"
    assert env_map["QSTASH_URL"]["value"] == "https://qstash.upstash.io"
    for secret_key in (
        "DATABASE_URL",
        "REDIS_URL",
        "LLM_API",
        "RAZORPAY_WEBHOOK_SECRET",
        "BACKEND_PUBLIC_URL",
        "QSTASH_TOKEN",
        "QSTASH_CURRENT_SIGNING_KEY",
        "QSTASH_NEXT_SIGNING_KEY",
    ):
        assert env_map[secret_key].get("sync") is False

    # Future paid worker topology preserved in render.production.yaml
    prod_cfg = yaml.safe_load(
        (_REPO_ROOT / "render.production.yaml").read_text(encoding="utf-8")
    )
    assert [s["name"] for s in prod_cfg["services"]] == [
        "stayos-api",
        "stayos-worker",
        "stayos-scheduler",
    ]


def test_cross_site_vercel_render_cookie_cors_csrf_and_qr_url(
    migrated_test_engine, monkeypatch
) -> None:
    vercel_origin = "https://stayos-demo.vercel.app"
    prod_settings = Settings(
        app_env="production",
        frontend_base_url=vercel_origin,
        cors_origins=[vercel_origin, "*"],
        cookie_samesite="auto",
        rate_limit_enabled=False,
    )
    assert prod_settings.effective_cors_origins == [vercel_origin]
    assert prod_settings.effective_cookie_samesite == "none"
    assert prod_settings.effective_cookie_secure is True

    # QR code must embed deployed Vercel URL rather than localhost
    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    with SessionLocal() as session:
        slug = f"qr-deploy-{uuid.uuid4().hex[:8]}"
        hotel = Hotel(name="Deploy QR Hotel", slug=slug)
        session.add(hotel)
        session.flush()
        rt = RoomType(
            hotel_id=hotel.id, name="Deluxe", capacity=2, nightly_rate_paise=450000
        )
        session.add(rt)
        session.flush()
        room = Room(hotel_id=hotel.id, type_id=rt.id, number="203")
        session.add(room)
        session.commit()

        qr = generate_room_qr(
            session,
            hotel_id=hotel.id,
            room_id=room.id,
            frontend_base_url=prod_settings.frontend_base_url,
        )
        assert qr.access_url == f"{vercel_origin}/guest/access?hotel={slug}&room=203"
        assert "localhost" not in qr.access_url

    # Exchange endpoint emits SameSite=None + Secure cookies for cross-site HTTPS
    fake_out = GuestSessionExchangeOut(
        session_token="cross-site-tok",
        expires_at=datetime(2026, 12, 22, 18, 29, 59, tzinfo=timezone.utc),
        stay_id=uuid.uuid4(),
        hotel_id=uuid.uuid4(),
        hotel_name="Deploy QR Hotel",
        room_number="203",
    )
    monkeypatch.setattr(
        "app.modules.stays.router.exchange_guest_credential",
        lambda *_a, **_kw: (fake_out, "cross-site-tok"),
    )
    monkeypatch.setattr("app.modules.stays.router.get_settings", lambda: prod_settings)
    monkeypatch.setattr("app.core.security.get_settings", lambda: prod_settings)
    app.dependency_overrides[get_db] = lambda: SimpleNamespace(commit=lambda: None)
    reset_rate_limiter()
    try:
        client = TestClient(app)
        res = client.post(
            "/api/v1/guest/session/exchange",
            headers={"Origin": vercel_origin},
            json={"credential": "cred-1", "hotel_slug": "qr-deploy", "room_number": "203"},
        )
        assert res.status_code == 200
        assert res.json()["csrf_token"]
        set_cookies = [h.lower() for h in res.headers.get_list("set-cookie")]
        assert len(set_cookies) == 2
        for hdr in set_cookies:
            assert "samesite=none" in hdr
            assert "secure" in hdr
        assert any(GUEST_SESSION_COOKIE_NAME in h and "httponly" in h for h in set_cookies)
        assert any(CSRF_COOKIE_NAME in h for h in set_cookies)

        # CSRF origin helper & CORS middleware with deployed Vercel allowlist
        assert _allowed_origin(vercel_origin, prod_settings) is True
        assert _allowed_origin("https://attacker.example", prod_settings) is False

        cors_app = FastAPI()
        cors_app.add_middleware(
            CORSMiddleware,
            allow_origins=prod_settings.effective_cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
        )

        @cors_app.post("/probe")
        def _probe():
            return {"ok": True}

        cors_client = TestClient(cors_app)
        preflight_ok = cors_client.options(
            "/probe",
            headers={
                "Origin": vercel_origin,
                "Access-Control-Request-Method": "POST",
            },
        )
        assert preflight_ok.headers.get("access-control-allow-origin") == vercel_origin

        preflight_bad = cors_client.options(
            "/probe",
            headers={
                "Origin": "https://attacker.example",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert "access-control-allow-origin" not in preflight_bad.headers
    finally:
        app.dependency_overrides.clear()
        reset_rate_limiter()


def test_frontend_exposes_zero_backend_secret_names() -> None:
    forbidden = (
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "REDIS_URL",
        "LLM_API",
        "RAZORPAY_WEBHOOK_SECRET",
        "SUPABASE_JWT_SECRET",
        "QSTASH_TOKEN",
        "QSTASH_CURRENT_SIGNING_KEY",
        "QSTASH_NEXT_SIGNING_KEY",
    )
    frontend_src = [
        *(_REPO_ROOT / "frontend" / "app").rglob("*.ts*"),
        *(_REPO_ROOT / "frontend" / "lib").rglob("*.ts*"),
    ]
    assert frontend_src
    for file_path in frontend_src:
        text = file_path.read_text(encoding="utf-8")
        for var_name in forbidden:
            assert var_name not in text, f"{var_name} referenced in {file_path}"
