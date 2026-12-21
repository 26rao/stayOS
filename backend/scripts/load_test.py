from __future__ import annotations

import json
import math
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings
from app.core.connections import build_db_engine
from app.core.security import reset_rate_limiter
from app.db.session import get_db
from app.main import app
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem, MenuItem, Order, Recipe
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.service import hash_guest_token


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[idx], 2)


def run_concurrency_load_test(engine, *, concurrency: int = 8) -> dict[str, Any]:
    """Run concurrent availability, booking race, stock-contention order, and concierge load."""
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    reset_rate_limiter(get_settings().normalized_redis_url)

    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    booking_arrival = today + timedelta(days=7)
    booking_departure = booking_arrival + timedelta(days=2)

    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        hotel = Hotel(
            name="Load Test Hotel (Fictional)",
            slug="load-test-hotel",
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

        r101 = Room(
            hotel_id=hotel.id, type_id=rt.id, number="101", operational_status="ready"
        )
        r102 = Room(
            hotel_id=hotel.id, type_id=rt.id, number="102", operational_status="ready"
        )
        session.add_all([r101, r102])
        session.flush()

        guest = Guest(hotel_id=hotel.id, name="Load Guest")
        session.add(guest)
        session.flush()

        res = Reservation(
            hotel_id=hotel.id,
            guest_id=guest.id,
            room_id=r101.id,
            arrival_date=today - timedelta(days=1),
            departure_date=today + timedelta(days=2),
            guests_count=1,
            status="checked_in",
            nightly_rate_snapshot=300000,
            booking_reference="LOAD-101",
        )
        session.add(res)
        session.flush()

        now_utc = datetime.now(timezone.utc)
        stay = Stay(
            hotel_id=hotel.id,
            reservation_id=res.id,
            room_id=r101.id,
            checked_in_at=now_utc,
        )
        session.add(stay)
        session.flush()

        guest_tok = "load-test-guest-token"
        session.add(
            GuestSession(
                hotel_id=hotel.id,
                stay_id=stay.id,
                token_hash=hash_guest_token(guest_tok),
                exchanged_at=now_utc,
                expires_at=now_utc + timedelta(days=2),
            )
        )

        # Limited inventory: only 3 units available across `concurrency` competing orders!
        inv = InventoryItem(
            hotel_id=hotel.id,
            name="Limited Espresso Shot",
            unit="shots",
            quantity=Decimal("3.000"),
            reorder_threshold=Decimal("1.000"),
        )
        menu = MenuItem(
            hotel_id=hotel.id,
            name="Espresso",
            price_paise=15000,
            available=True,
        )
        session.add_all([inv, menu])
        session.flush()
        session.add(
            Recipe(
                hotel_id=hotel.id,
                menu_item_id=menu.id,
                inventory_item_id=inv.id,
                quantity_per_item=Decimal("1.000"),
            )
        )
        session.commit()

        room_102_id = str(r102.id)
        menu_id = str(menu.id)
        inv_id = inv.id
        hotel_id = hotel.id

    def _override_db():
        s = SessionLocal()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    latencies: list[float] = []
    status_codes: list[int] = []
    started_all = time.perf_counter()

    try:
        def _avail_worker(_idx: int) -> tuple[int, float]:
            client = TestClient(app)
            t0 = time.perf_counter()
            r = client.get(
                "/api/v1/public/load-test-hotel/availability",
                params={
                    "arrival": booking_arrival.isoformat(),
                    "departure": booking_departure.isoformat(),
                    "guests": 1,
                },
            )
            return r.status_code, (time.perf_counter() - t0) * 1000.0

        def _booking_race_worker(idx: int) -> tuple[int, float]:
            client = TestClient(app)
            t0 = time.perf_counter()
            r = client.post(
                "/api/v1/public/load-test-hotel/reservations",
                json={
                    "room_id": room_102_id,
                    "arrival_date": booking_arrival.isoformat(),
                    "departure_date": booking_departure.isoformat(),
                    "guests": 1,
                    "guest_name": f"Racer {idx}",
                },
            )
            if r.status_code != 201:
                print(
                    f"Booking racer {idx}: "
                    f"status={r.status_code}, "
                    f"response={r.text}",
                    flush=True,
                )

            return r.status_code, (time.perf_counter() - t0) * 1000.0

        def _order_race_worker(idx: int) -> tuple[int, float]:
            client = TestClient(app)
            t0 = time.perf_counter()
            r = client.post(
                "/api/v1/guest/orders",
                headers={
                    "Authorization": f"Bearer {guest_tok}",
                    "Idempotency-Key": f"load-ord-{idx}",
                },
                json={"items": [{"menu_item_id": menu_id, "quantity": 1}]},
            )
            return r.status_code, (time.perf_counter() - t0) * 1000.0

        def _concierge_worker(_idx: int) -> tuple[int, float]:
            client = TestClient(app)
            t0 = time.perf_counter()
            r = client.post(
                "/api/v1/guest/assistant/messages",
                headers={"Authorization": f"Bearer {guest_tok}"},
                json={"message": "What is on the menu?"},
            )
            return r.status_code, (time.perf_counter() - t0) * 1000.0

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            avail_results = list(pool.map(_avail_worker, range(concurrency)))
            booking_results = list(pool.map(_booking_race_worker, range(concurrency)))
            order_results = list(pool.map(_order_race_worker, range(concurrency)))
            ai_results = list(pool.map(_concierge_worker, range(min(concurrency, 6))))

        all_results = avail_results + booking_results + order_results + ai_results
        for code, ms in all_results:
            status_codes.append(code)
            latencies.append(ms)
    finally:
        app.dependency_overrides.clear()

    total_s = round(time.perf_counter() - started_all, 3)
    with SessionLocal() as session:
        bookings_102 = (
            session.scalar(
                select(func.count())
                .select_from(Reservation)
                .where(
                    Reservation.hotel_id == hotel_id,
                    Reservation.room_id == uuid.UUID(room_102_id),
                )
            )
            or 0
        )
        orders_placed = (
            session.scalar(
                select(func.count())
                .select_from(Order)
                .where(Order.hotel_id == hotel_id)
            )
            or 0
        )
        inv_after = session.get(InventoryItem, inv_id)
        remaining_qty = float(inv_after.quantity) if inv_after else -1.0

    server_5xx = sum(1 for c in status_codes if c >= 500)
    return {
        "total_requests": len(all_results),
        "concurrency": concurrency,
        "duration_s": total_s,
        "throughput_rps": round(len(all_results) / max(0.001, total_s), 2),
        "p50_ms": _percentile(latencies, 50),
        "p95_ms": _percentile(latencies, 95),
        "p99_ms": _percentile(latencies, 99),
        "server_5xx_errors": server_5xx,
        "availability_200_count": sum(1 for c, _ in avail_results if c == 200),
        "overlapping_booking_winners": int(bookings_102),
        "stock_limited_orders_placed": int(orders_placed),
        "remaining_stock": remaining_qty,
        "concierge_200_count": sum(1 for c, _ in ai_results if c == 200),
    }


def main() -> int:
    settings = get_settings()
    test_url = settings.normalized_test_database_url
    if not test_url or test_url == settings.normalized_database_url:
        print("ERROR: Distinct TEST_DATABASE_URL is required for load testing.")
        return 1

    engine = build_db_engine(test_url, pool_size=8, max_overflow=8)
    try:
        metrics = run_concurrency_load_test(engine, concurrency=8)
    finally:
        engine.dispose()

    print(json.dumps(metrics, indent=2))
    ok = (
        metrics["server_5xx_errors"] == 0
        and metrics["overlapping_booking_winners"] == 1
        and metrics["stock_limited_orders_placed"] == 3
        and metrics["remaining_stock"] == 0.0
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
