from __future__ import annotations

import hashlib
import json
import sys
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import sessionmaker

_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.config import get_settings
from app.core.connections import build_db_engine
from app.modules.auth.models import Membership
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem, MenuItem
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay


_DRILL_TABLES = [
    ("hotels", Hotel),
    ("room_types", RoomType),
    ("rooms", Room),
    ("memberships", Membership),
    ("guests", Guest),
    ("reservations", Reservation),
    ("stays", Stay),
    ("menu_items", MenuItem),
    ("inventory_items", InventoryItem),
]


def _serialize_value(val: Any) -> Any:
    if isinstance(val, (uuid.UUID, Decimal)):
        return str(val)
    if isinstance(val, (datetime, date)):
        return val.isoformat()
    return val


def run_backup_restore_drill(engine) -> dict[str, Any]:
    """Execute a logical snapshot -> wipe -> restore -> checksum verification drill on test DB."""
    started = time.perf_counter()
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)

    # 1. Seed representative synthetic tenant state
    with SessionLocal() as session:
        session.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )
        hotel = Hotel(
            name="Backup Drill Resort (Fictional)",
            slug="backup-drill-resort",
            timezone="Asia/Kolkata",
            currency="INR",
        )
        session.add(hotel)
        session.flush()

        rt = RoomType(
            hotel_id=hotel.id, name="Courtyard Suite", capacity=2, nightly_rate_paise=450000
        )
        session.add(rt)
        session.flush()

        room = Room(
            hotel_id=hotel.id, type_id=rt.id, number="201", operational_status="ready"
        )
        session.add(room)
        session.flush()

        guest = Guest(hotel_id=hotel.id, name="Synthetic Backup Guest")
        session.add(guest)
        session.flush()

        res = Reservation(
            hotel_id=hotel.id,
            guest_id=guest.id,
            room_id=room.id,
            arrival_date=date(2026, 12, 20),
            departure_date=date(2026, 12, 22),
            guests_count=2,
            status="checked_in",
            nightly_rate_snapshot=450000,
            booking_reference="BKP-201",
        )
        session.add(res)
        session.flush()

        stay = Stay(
            hotel_id=hotel.id,
            reservation_id=res.id,
            room_id=room.id,
            checked_in_at=datetime.now(timezone.utc),
        )
        session.add(stay)
        session.add(
            MenuItem(hotel_id=hotel.id, name="Idli Sambar", price_paise=15000, available=True)
        )
        session.add(
            InventoryItem(
                hotel_id=hotel.id,
                name="Tea Bags",
                unit="pcs",
                quantity=Decimal("50.000"),
                reorder_threshold=Decimal("10.000"),
            )
        )
        session.commit()

    # 2. Logical backup export + checksum computation
    snapshot: dict[str, list[dict[str, Any]]] = {}
    pre_counts: dict[str, int] = {}
    with SessionLocal() as session:
        for table_name, model_cls in _DRILL_TABLES:
            rows = session.scalars(select(model_cls).order_by(model_cls.id.asc())).all()
            pre_counts[table_name] = len(rows)
            serialized_rows: list[dict[str, Any]] = []
            for row in rows:
                col_dict = {
                    col.name: _serialize_value(getattr(row, col.name))
                    for col in model_cls.__table__.columns
                }
                serialized_rows.append(col_dict)
            snapshot[table_name] = serialized_rows

    backup_bytes = json.dumps(snapshot, sort_keys=True).encode("utf-8")
    pre_sha256 = hashlib.sha256(backup_bytes).hexdigest()

    # 3. Simulate total data wipe & confirm 0 rows remain
    with engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE stays, reservations, guests, memberships, rooms, room_types, menu_items, inventory_items, hotels CASCADE"
            )
        )
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(Hotel)) == 0

    # 4. Restore from serialized backup in dependency order & verify row counts + checksum
    parsed_backup = json.loads(backup_bytes.decode("utf-8"))
    with engine.begin() as conn:
        for table_name, model_cls in _DRILL_TABLES:
            rows_to_insert = parsed_backup[table_name]
            if rows_to_insert:
                conn.execute(model_cls.__table__.insert(), rows_to_insert)

    restored_snapshot: dict[str, list[dict[str, Any]]] = {}
    post_counts: dict[str, int] = {}
    with SessionLocal() as session:
        for table_name, model_cls in _DRILL_TABLES:
            rows = session.scalars(select(model_cls).order_by(model_cls.id.asc())).all()
            post_counts[table_name] = len(rows)
            restored_snapshot[table_name] = [
                {
                    col.name: _serialize_value(getattr(row, col.name))
                    for col in model_cls.__table__.columns
                }
                for row in rows
            ]

    post_sha256 = hashlib.sha256(
        json.dumps(restored_snapshot, sort_keys=True).encode("utf-8")
    ).hexdigest()

    duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return {
        "tables_verified": len(_DRILL_TABLES),
        "pre_counts": pre_counts,
        "post_counts": post_counts,
        "rows_restored": sum(post_counts.values()),
        "backup_bytes": len(backup_bytes),
        "checksum_match": pre_sha256 == post_sha256,
        "counts_match": pre_counts == post_counts,
        "duration_ms": duration_ms,
    }


def main() -> int:
    settings = get_settings()
    test_url = settings.normalized_test_database_url
    if not test_url or test_url == settings.normalized_database_url:
        print("ERROR: Distinct TEST_DATABASE_URL is required for backup/restore drill.")
        return 1

    engine = build_db_engine(test_url, pool_size=4, max_overflow=2)
    try:
        result = run_backup_restore_drill(engine)
    finally:
        engine.dispose()

    print(json.dumps(result, indent=2))
    return 0 if (result["checksum_match"] and result["counts_match"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
