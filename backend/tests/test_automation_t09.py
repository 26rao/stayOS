from __future__ import annotations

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

from app.core.config import Settings, get_settings
from app.core.connections import build_redis_client
from app.db.session import get_db
from app.main import app
from app.modules.auth.jwt import decode_supabase_jwt
from app.modules.auth.service import onboard_hotel_member
from app.modules.automation.email_adapter import DevEmailAdapter
from app.modules.automation.models import Notification
from app.modules.automation.service import (
    handle_outbox_automation,
    run_arrival_reminders,
    run_low_stock_alerts,
    run_task_overdue_escalations,
)
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import StaffTask
from app.modules.orders.models import InventoryItem
from app.modules.realtime.models import OutboxEvent
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import publish_pending_outbox_events
from app.modules.reservations.models import Guest, Reservation
from app.modules.reservations.schemas import PublicReservationCreate
from app.modules.reservations.service import create_public_reservation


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


def _reset_and_seed_t09(SessionLocal):
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        session.commit()

        hotel_a = Hotel(name="Banyan Auto", slug="banyan-t09", timezone="Asia/Kolkata")
        hotel_b = Hotel(name="Other Auto", slug="other-t09", timezone="Asia/Kolkata")
        session.add_all([hotel_a, hotel_b])
        session.flush()

        rt_a = RoomType(
            hotel_id=hotel_a.id, name="Standard", capacity=2, nightly_rate_paise=350000
        )
        session.add(rt_a)
        session.flush()

        room_101 = Room(hotel_id=hotel_a.id, type_id=rt_a.id, number="101")
        room_102 = Room(hotel_id=hotel_a.id, type_id=rt_a.id, number="102")
        session.add_all([room_101, room_102])
        session.flush()

        inv_low = InventoryItem(
            hotel_id=hotel_a.id,
            name="Tea Leaves",
            unit="kg",
            quantity=Decimal("1.000"),
            reorder_threshold=Decimal("1.000"),
        )
        inv_ok = InventoryItem(
            hotel_id=hotel_a.id,
            name="Sugar",
            unit="kg",
            quantity=Decimal("5.000"),
            reorder_threshold=Decimal("1.000"),
        )
        session.add_all([inv_low, inv_ok])
        session.commit()

        owner_a_uid = uuid.uuid4()
        rec_a_uid = uuid.uuid4()
        owner_b_uid = uuid.uuid4()
        onboard_hotel_member(
            session, hotel_slug="banyan-t09", auth_user_id=owner_a_uid, role="owner"
        )
        onboard_hotel_member(
            session, hotel_slug="banyan-t09", auth_user_id=rec_a_uid, role="reception"
        )
        onboard_hotel_member(
            session, hotel_slug="other-t09", auth_user_id=owner_b_uid, role="owner"
        )

        return {
            "hotel_a_id": hotel_a.id,
            "room_101_id": room_101.id,
            "room_102_id": room_102.id,
            "owner_a_uid": owner_a_uid,
            "rec_a_uid": rec_a_uid,
            "owner_b_uid": owner_b_uid,
        }


def test_celery_app_registers_tasks_and_beat_schedule() -> None:
    import app.workflows.tasks  # noqa: F401
    from app.workflows.celery_app import celery_app

    for name in (
        "stayos.process_outbox",
        "stayos.escalate_overdue_tasks",
        "stayos.check_low_stock_alerts",
        "stayos.send_arrival_reminders",
    ):
        assert name in celery_app.tasks

    assert set(celery_app.conf.beat_schedule.keys()) == {
        "outbox-polling",
        "task-overdue-escalation",
        "low-stock-alerts",
        "arrival-reminders",
    }


def test_duplicate_event_dedupe_retry_after_failure_and_dead_letter_visibility(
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

    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    ids = _reset_and_seed_t09(SessionLocal)

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    redis_client = build_redis_client(settings.normalized_redis_url)
    try:
        # 1. Create booking -> creates OutboxEvent(reservation.created)
        with SessionLocal() as session:
            booking, _ = create_public_reservation(
                session,
                slug="banyan-t09",
                payload=PublicReservationCreate(
                    room_id=ids["room_101_id"],
                    arrival_date=date(2026, 12, 25),
                    departure_date=date(2026, 12, 27),
                    guests=1,
                    guest_name="Kiran Joshi",
                    guest_email="kiran@example.com",
                ),
                idempotency_key="t09-book-1",
            )

        # 2. Simulate flaky email failure on first attempt, then recovery on retry
        class _FlakyEmailAdapter(DevEmailAdapter):
            def __init__(self) -> None:
                super().__init__()
                self.calls = 0

            def send_email(self, *, recipient: str, subject: str, body: str) -> None:
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError("transient smtp timeout")
                super().send_email(recipient=recipient, subject=subject, body=body)

        flaky_adapter = _FlakyEmailAdapter()
        t0 = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)

        with SessionLocal() as session:
            ev = session.scalar(select(OutboxEvent))
            assert ev is not None
            ev.next_attempt_at = t0
            session.commit()

            processed = publish_pending_outbox_events(
                session,
                redis_client,
                now_utc=t0,
                on_event=lambda s, e: handle_outbox_automation(
                    s, e, email_adapter=flaky_adapter
                ),
            )
            assert processed == 0
            session.refresh(ev)
            assert ev.attempts == 1
            assert ev.processed_at is None
            assert ev.failed_at is None
            assert ev.next_attempt_at > t0
            assert session.scalar(select(func.count()).select_from(Notification)) == 0

            # Retry before backoff elapses -> skipped
            assert (
                publish_pending_outbox_events(
                    session,
                    redis_client,
                    now_utc=t0 + timedelta(seconds=1),
                    on_event=lambda s, e: handle_outbox_automation(
                        s, e, email_adapter=flaky_adapter
                    ),
                )
                == 0
            )

            # Retry after backoff elapses -> succeeds
            processed_retry = publish_pending_outbox_events(
                session,
                redis_client,
                now_utc=t0 + timedelta(seconds=10),
                on_event=lambda s, e: handle_outbox_automation(
                    s, e, email_adapter=flaky_adapter
                ),
            )
            assert processed_retry == 1
            assert len(flaky_adapter.sent) == 1
            assert session.scalar(select(func.count()).select_from(Notification)) == 2

        # 3. Duplicate OutboxEvent for same reservation does NOT duplicate notification or email
        with SessionLocal() as session:
            dup_ev = enqueue_outbox_event(
                session,
                hotel_id=ids["hotel_a_id"],
                event_type="reservation.created",
                entity_id=booking.id,
                version=2,
            )
            dup_ev.next_attempt_at = t0
            session.commit()

            assert (
                publish_pending_outbox_events(
                    session,
                    redis_client,
                    now_utc=t0 + timedelta(seconds=20),
                    on_event=lambda s, e: handle_outbox_automation(
                        s, e, email_adapter=flaky_adapter
                    ),
                )
                == 1
            )
            # Still exactly 2 Notification rows (1 in_app + 1 email) and 1 sent email!
            assert session.scalar(select(func.count()).select_from(Notification)) == 2
            assert len(flaky_adapter.sent) == 1

        # 4. Bounded attempts -> dead-lettered event visible via owner API (403 reception, 404 other hotel)
        with SessionLocal() as session:
            booking2, _ = create_public_reservation(
                session,
                slug="banyan-t09",
                payload=PublicReservationCreate(
                    room_id=ids["room_102_id"],
                    arrival_date=date(2026, 12, 28),
                    departure_date=date(2026, 12, 29),
                    guests=1,
                    guest_name="Dead Letter Guest",
                    guest_email="dl@example.com",
                ),
                idempotency_key="t09-book-2",
            )
            ev2 = session.scalar(
                select(OutboxEvent).where(OutboxEvent.entity_id == booking2.id)
            )
            assert ev2 is not None
            ev2.next_attempt_at = t0
            session.commit()

            class _AlwaysFailEmail:
                def send_email(self, **_kwargs) -> None:
                    raise RuntimeError("permanent failure")

            for step in range(3):
                publish_pending_outbox_events(
                    session,
                    redis_client,
                    max_attempts=3,
                    now_utc=t0 + timedelta(minutes=step * 10),
                    on_event=lambda s, e: handle_outbox_automation(
                        s, e, email_adapter=_AlwaysFailEmail()
                    ),
                )
            session.refresh(ev2)
            assert ev2.attempts == 3
            assert ev2.failed_at is not None

        client = TestClient(app)
        own_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_a_uid']))}"}
        rec_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['rec_a_uid']))}"}
        oth_hdr = {"Authorization": f"Bearer {_make_jwt(priv, sub=str(ids['owner_b_uid']))}"}

        notifs_res = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/notifications", headers=rec_hdr
        )
        assert notifs_res.status_code == 200
        assert notifs_res.json()["total"] == 2

        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/automation/failed-events",
                headers=rec_hdr,
            ).status_code
            == 403
        )
        assert (
            client.get(
                f"/api/v1/hotels/{ids['hotel_a_id']}/automation/failed-events",
                headers=oth_hdr,
            ).status_code
            == 404
        )
        failed_res = client.get(
            f"/api/v1/hotels/{ids['hotel_a_id']}/automation/failed-events",
            headers=own_hdr,
        )
        assert failed_res.status_code == 200
        assert failed_res.json()["total"] == 1
        assert failed_res.json()["items"][0]["attempts"] == 3
    finally:
        redis_client.close()
        app.dependency_overrides.clear()


def test_scheduled_jobs_with_controlled_clock(migrated_test_engine) -> None:
    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    ids = _reset_and_seed_t09(SessionLocal)
    email_adapter = DevEmailAdapter()

    base_now = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)  # 15:30 IST on Dec 24

    with SessionLocal() as session:
        # Task due at base_now + 60m
        task = StaffTask(
            hotel_id=ids["hotel_a_id"],
            room_id=ids["room_101_id"],
            department="housekeeping",
            title="Deliver towels",
            status="assigned",
            due_at=base_now + timedelta(minutes=60),
        )
        session.add(task)

        # Confirmed reservation arriving tomorrow (Dec 25) + cancelled reservation arriving Dec 25
        g1 = Guest(hotel_id=ids["hotel_a_id"], name="Asha", email="asha@example.com")
        g2 = Guest(hotel_id=ids["hotel_a_id"], name="Cancelled", email="canc@example.com")
        session.add_all([g1, g2])
        session.flush()

        session.add_all(
            [
                Reservation(
                    hotel_id=ids["hotel_a_id"],
                    guest_id=g1.id,
                    room_id=ids["room_101_id"],
                    arrival_date=date(2026, 12, 25),
                    departure_date=date(2026, 12, 27),
                    guests_count=1,
                    status="confirmed",
                    nightly_rate_snapshot=350000,
                    booking_reference="STY-ARR1",
                ),
                Reservation(
                    hotel_id=ids["hotel_a_id"],
                    guest_id=g2.id,
                    room_id=ids["room_102_id"],
                    arrival_date=date(2026, 12, 25),
                    departure_date=date(2026, 12, 27),
                    guests_count=1,
                    status="cancelled",
                    nightly_rate_snapshot=350000,
                    booking_reference="STY-CANC1",
                ),
            ]
        )
        session.commit()
        task_id = task.id

    with SessionLocal() as session:
        # 1. Overdue escalation before due_at -> 0; after due_at -> 1; repeat -> 0
        assert (
            run_task_overdue_escalations(
                session, now_utc=base_now + timedelta(minutes=30)
            )
            == 0
        )
        assert (
            run_task_overdue_escalations(
                session, now_utc=base_now + timedelta(minutes=65)
            )
            == 1
        )
        assert (
            run_task_overdue_escalations(
                session, now_utc=base_now + timedelta(minutes=70)
            )
            == 0
        )
        task_row = session.get(StaffTask, task_id)
        assert task_row is not None
        assert task_row.escalated_at == base_now + timedelta(minutes=65)
        assert task_row.status == "assigned"

        # 2. Low-stock alerts: 1 item <= threshold -> 1 on Dec 24, 0 on repeat Dec 24, 1 on Dec 25
        assert run_low_stock_alerts(session, now_utc=base_now) == 1
        assert (
            run_low_stock_alerts(session, now_utc=base_now + timedelta(hours=1)) == 0
        )
        assert run_low_stock_alerts(session, now_utc=base_now + timedelta(days=1)) == 1

        # 3. Arrival reminders: 0 on Dec 23; 2 (in_app + email) for confirmed Dec 25 guest on Dec 24; 0 on repeat
        assert (
            run_arrival_reminders(
                session,
                now_utc=base_now - timedelta(days=1),
                email_adapter=email_adapter,
            )
            == 0
        )
        assert (
            run_arrival_reminders(
                session, now_utc=base_now, email_adapter=email_adapter
            )
            == 2
        )
        assert (
            run_arrival_reminders(
                session,
                now_utc=base_now + timedelta(hours=2),
                email_adapter=email_adapter,
            )
            == 0
        )
        assert [m.recipient for m in email_adapter.sent] == ["asha@example.com"]
