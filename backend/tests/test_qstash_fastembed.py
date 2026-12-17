from __future__ import annotations

import base64
import hashlib
import math
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import reset_rate_limiter
from app.db.session import get_db
from app.main import app
from app.modules.automation.models import Notification
from app.modules.automation.qstash import verify_qstash_signature
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem
from app.modules.operations.models import StaffTask
from app.modules.realtime.models import OutboxEvent
from app.modules.reservations.schemas import PublicReservationCreate
from app.modules.reservations.service import create_public_reservation
from app.rag.models import DocumentChunk
from app.rag.providers import _FastEmbedder
from app.rag.service import ingest_knowledge_document, query_hotel_knowledge
from app.workflows import tasks as celery_tasks
from app.workflows.celery_app import create_celery_app


def _cosine_sim(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _sign_qstash_jwt(
    secret: str,
    *,
    sub: str,
    raw_body: bytes = b"{}",
    iss: str = "Upstash",
    exp_delta_seconds: int = 120,
    padded_body_digest: bool = False,
) -> str:
    now = datetime.now(timezone.utc)
    body_digest = base64.urlsafe_b64encode(hashlib.sha256(raw_body).digest()).decode(
        "ascii"
    )
    if not padded_body_digest:
        body_digest = body_digest.removesuffix("=")
    return jwt.encode(
        {
            "iss": iss,
            "sub": sub,
            "exp": int((now + timedelta(seconds=exp_delta_seconds)).timestamp()),
            "nbf": int((now - timedelta(seconds=5)).timestamp()),
            "body": body_digest,
        },
        secret,
        algorithm="HS256",
    )


@pytest.mark.parametrize("padded", [False, True])
def test_qstash_body_digest_padding_preserves_raw_body_verification(
    padded: bool,
) -> None:
    secret = "test-qstash-signing-key-32-characters"
    base_url = "https://demo.stayos.example"
    path = "/api/v1/internal/qstash/low-stock"
    url = f"{base_url}{path}"
    settings = Settings(qstash_current_signing_key=secret, backend_public_url=base_url)
    signature = _sign_qstash_jwt(secret, sub=url, padded_body_digest=padded)
    request = {"request_url": url, "request_path": path, "settings": settings}

    assert verify_qstash_signature(signature, raw_body=b"{}", **request)["sub"] == url
    with pytest.raises(AppError, match="body digest mismatch"):
        verify_qstash_signature(signature, raw_body=b"{ }", **request)


def test_fastembed_384_real_embeddings_and_non_mixing_version_isolation(
    migrated_test_engine,
) -> None:
    auto_settings = Settings(
        rag_provider="groq",
        llm_api="dummy-key",
        rag_embedding_provider="auto",
    )
    assert auto_settings.effective_embedding_provider == "fastembed"

    embedder = _FastEmbedder("sentence-transformers/all-MiniLM-L6-v2", 384)
    assert embedder.model_version == "fastembed/all-MiniLM-L6-v2-384"

    vecs = embedder.embed(
        [
            "Breakfast buffet is served from 7:00 AM to 10:30 AM daily.",
            "The rooftop swimming pool requires towels returned by dusk.",
            "What time does morning breakfast open?",
        ]
    )
    assert len(vecs) == 3
    for v in vecs:
        assert len(v) == 384
        assert abs(math.sqrt(sum(x * x for x in v)) - 1.0) < 1e-3
    assert _cosine_sim(vecs[2], vecs[0]) > _cosine_sim(vecs[2], vecs[1])

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    fast_settings = Settings(
        rag_provider="fake",
        rag_embedding_provider="fastembed",
        rag_embedding_model="sentence-transformers/all-MiniLM-L6-v2",
        rag_embedding_dim=384,
    )
    fake_settings = Settings(
        rag_provider="fake",
        rag_embedding_provider="fake",
        rag_embedding_dim=384,
    )
    actor_id = uuid.uuid4()
    with SessionLocal() as session:
        hotel = Hotel(name="FastEmbed Hotel", slug=f"fe-{uuid.uuid4().hex[:8]}")
        session.add(hotel)
        session.commit()

        # Ingest a legacy fake-version chunk and force its vector to match the query
        ingest_knowledge_document(
            session,
            hotel_id=hotel.id,
            actor_auth_user_id=actor_id,
            actor_role="owner",
            title="Legacy Fake Doc",
            filename="legacy.txt",
            content_type="text/plain",
            raw_bytes=b"Breakfast is never served on Mondays according to legacy doc.",
            settings=fake_settings,
        )
        legacy_chunk = session.scalar(
            select(DocumentChunk).where(DocumentChunk.hotel_id == hotel.id)
        )
        assert legacy_chunk is not None
        assert legacy_chunk.embedding_model_version == "fake-hash-rag-v1-384"
        legacy_chunk.embedding = vecs[2]
        session.commit()

        ingest_knowledge_document(
            session,
            hotel_id=hotel.id,
            actor_auth_user_id=actor_id,
            actor_role="owner",
            title="Guest Breakfast Handbook",
            filename="breakfast.txt",
            content_type="text/plain",
            raw_bytes=b"Breakfast buffet is served from 7:00 AM to 10:30 AM daily in the Garden Courtyard.",
            settings=fast_settings,
        )

        resp = query_hotel_knowledge(
            session,
            hotel_id=hotel.id,
            query="What time is breakfast served?",
            top_k=5,
            settings=fast_settings,
            retrieval_mode="vector_only",
        )
        assert not resp.abstained
        assert resp.embedding_model_version == "fastembed/all-MiniLM-L6-v2-384"
        assert resp.citations
        assert all("Legacy" not in c.title for c in resp.citations)
        assert any("7:00 AM" in c.snippet for c in resp.citations)


def test_qstash_callbacks_signature_rotation_scheduler_isolation_and_execution(
    migrated_test_engine, monkeypatch
) -> None:
    current_key = "qstash_curr_secret_0123456789abcdef"
    next_key = "qstash_next_secret_fedcba9876543210"
    public_base = "https://stayos-api.onrender.com"

    qstash_settings = Settings(
        app_env="production",
        automation_scheduler="qstash",
        backend_public_url=public_base,
        qstash_current_signing_key=current_key,
        qstash_next_signing_key=next_key,
        redis_url="redis://localhost:6379/0",
        rate_limit_enabled=False,
    )
    celery_settings = qstash_settings.model_copy(
        update={"automation_scheduler": "celery"}
    )

    # 1. Prevent dual execution: QStash mode disables Celery Beat & Celery task execution
    monkeypatch.setattr("app.workflows.celery_app.get_settings", lambda: qstash_settings)
    disabled_celery = create_celery_app()
    assert disabled_celery.conf.beat_schedule == {}

    monkeypatch.setattr("app.workflows.tasks.get_settings", lambda: qstash_settings)
    with pytest.raises(RuntimeError, match="AUTOMATION_SCHEDULER"):
        celery_tasks.escalate_overdue_tasks_task()

    # 2. Seed isolated automation dataset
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

        hotel = Hotel(name="QStash Hotel", slug="qstash-hotel", timezone="Asia/Kolkata")
        session.add(hotel)
        session.flush()
        rt = RoomType(
            hotel_id=hotel.id, name="Deluxe", capacity=2, nightly_rate_paise=400000
        )
        session.add(rt)
        session.flush()
        room = Room(hotel_id=hotel.id, type_id=rt.id, number="105")
        session.add(room)
        session.flush()

        # Overdue housekeeping task
        session.add(
            StaffTask(
                hotel_id=hotel.id,
                room_id=room.id,
                department="housekeeping",
                title="Refresh towels",
                status="pending",
                due_at=datetime.now(timezone.utc) - timedelta(hours=2),
            )
        )
        # Low-stock inventory item
        session.add(
            InventoryItem(
                hotel_id=hotel.id,
                name="Coffee Beans",
                unit="kg",
                quantity=Decimal("0.500"),
                reorder_threshold=Decimal("1.000"),
            )
        )
        session.commit()

        # Tomorrow's arrival (also enqueues outbox event reservation.created)
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
        create_public_reservation(
            session,
            slug="qstash-hotel",
            payload=PublicReservationCreate(
                room_id=room.id,
                arrival_date=tomorrow,
                departure_date=tomorrow + timedelta(days=2),
                guests=2,
                guest_name="Asha Nair",
                guest_email="asha@example.com",
            ),
            idempotency_key="qstash-seed-res-1",
        )
        ev = session.scalar(select(OutboxEvent))
        assert ev is not None
        ev.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=5)
        session.commit()

    published_channels: list[str] = []

    class _FakeRedis:
        def publish(self, channel: str, _msg: str) -> int:
            published_channels.append(channel)
            return 1

        def close(self) -> None:
            return None

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(
        "app.modules.automation.qstash.build_redis_client",
        lambda _url: _FakeRedis(),
    )
    monkeypatch.setattr(
        "app.modules.automation.router.get_settings",
        lambda: qstash_settings,
    )
    monkeypatch.setattr("app.core.security.get_settings", lambda: qstash_settings)
    app.dependency_overrides[get_db] = _override_db
    reset_rate_limiter()
    try:
        client = TestClient(app)

        # Missing signature -> 401
        r_missing = client.post("/api/v1/internal/qstash/overdue-tasks", content=b"{}")
        assert r_missing.status_code == 401

        # Tampered body -> 401
        sig_valid_body = _sign_qstash_jwt(
            current_key,
            sub=f"{public_base}/api/v1/internal/qstash/overdue-tasks",
            raw_body=b"{}",
        )
        r_tampered = client.post(
            "/api/v1/internal/qstash/overdue-tasks",
            content=b'{"tampered":true}',
            headers={"Upstash-Signature": sig_valid_body},
        )
        assert r_tampered.status_code == 401

        # Wrong sub path -> 401
        sig_wrong_sub = _sign_qstash_jwt(
            current_key,
            sub=f"{public_base}/api/v1/internal/qstash/low-stock",
            raw_body=b"{}",
        )
        r_wrong_sub = client.post(
            "/api/v1/internal/qstash/overdue-tasks",
            content=b"{}",
            headers={"Upstash-Signature": sig_wrong_sub},
        )
        assert r_wrong_sub.status_code == 401

        # Expired token -> 401
        sig_expired = _sign_qstash_jwt(
            current_key,
            sub=f"{public_base}/api/v1/internal/qstash/overdue-tasks",
            raw_body=b"{}",
            exp_delta_seconds=-30,
        )
        r_expired = client.post(
            "/api/v1/internal/qstash/overdue-tasks",
            content=b"{}",
            headers={"Upstash-Signature": sig_expired},
        )
        assert r_expired.status_code == 401

        # Unknown job with valid signature -> 404
        sig_unknown = _sign_qstash_jwt(
            current_key,
            sub=f"{public_base}/api/v1/internal/qstash/does-not-exist",
            raw_body=b"{}",
        )
        r_unknown = client.post(
            "/api/v1/internal/qstash/does-not-exist",
            content=b"{}",
            headers={"Upstash-Signature": sig_unknown},
        )
        assert r_unknown.status_code == 404

        # Execute all 4 jobs (including key rotation using next_key!)
        for idx, job_name in enumerate(
            ("outbox", "overdue-tasks", "low-stock", "arrival-reminders")
        ):
            signing_key = next_key if idx % 2 == 1 else current_key
            sig = _sign_qstash_jwt(
                signing_key,
                sub=f"{public_base}/api/v1/internal/qstash/{job_name}",
                raw_body=b"{}",
            )
            res = client.post(
                f"/api/v1/internal/qstash/{job_name}",
                content=b"{}",
                headers={"Upstash-Signature": sig},
            )
            assert res.status_code == 200, res.text
            assert res.json()["status"] == "ok"
            assert res.json()["processed"] >= 1

            # Second identical run must be idempotent (0 new notifications/outbox)
            res_repeat = client.post(
                f"/api/v1/internal/qstash/{job_name}",
                content=b"{}",
                headers={"Upstash-Signature": sig},
            )
            assert res_repeat.status_code == 200
            assert res_repeat.json()["processed"] == 0

        assert published_channels

        with SessionLocal() as session:
            notif_count = session.scalar(select(func.count()).select_from(Notification))
            assert notif_count is not None and notif_count >= 4

        # Scheduler mismatch: AUTOMATION_SCHEDULER=celery rejects QStash callbacks (409)
        monkeypatch.setattr(
            "app.modules.automation.router.get_settings",
            lambda: celery_settings,
        )
        r_conflict = client.post(
            "/api/v1/internal/qstash/overdue-tasks",
            content=b"{}",
            headers={"Upstash-Signature": sig_valid_body},
        )
        assert r_conflict.status_code == 409
    finally:
        app.dependency_overrides.clear()
        reset_rate_limiter()
