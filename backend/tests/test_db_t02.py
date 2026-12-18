from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.connections import build_db_engine
from app.db.premium_demo_seed import database_identity
from app.db.seed import seed_hotels_and_rooms
from app.modules.hotels.models import Hotel, Room, RoomType


def _get_test_db_url() -> str:
    settings = get_settings()
    test_url = settings.normalized_test_database_url
    if not test_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    if settings.normalized_database_url and database_identity(test_url) == database_identity(settings.normalized_database_url):
        pytest.fail("TEST_DATABASE_URL must be distinct from DATABASE_URL")
    return test_url


def _alembic_config(db_url: str) -> Config:
    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = db_url
    return cfg


@pytest.fixture(scope="module")
def test_engine():
    db_url = _get_test_db_url()
    engine = build_db_engine(db_url, pool_size=2, max_overflow=2)
    try:
        yield engine
    finally:
        engine.dispose()


def _reset_schema_to_empty(engine) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "DROP TABLE IF EXISTS agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, booking_groups, guests, memberships, rooms, room_types, hotels, alembic_version CASCADE"
            )
        )


def test_alembic_upgrade_from_empty_db_and_roundtrip(test_engine) -> None:
    db_url = _get_test_db_url()
    _reset_schema_to_empty(test_engine)

    cfg = _alembic_config(db_url)
    command.upgrade(cfg, "head")

    tables = set(inspect(test_engine).get_table_names())
    assert {"hotels", "room_types", "rooms", "booking_groups", "alembic_version"}.issubset(tables)

    # Verify latest migration downgrade -> upgrade round-trip cleanly too
    command.downgrade(cfg, "-1")
    command.upgrade(cfg, "head")
    tables_after_up = set(inspect(test_engine).get_table_names())
    assert {"hotels", "room_types", "rooms"}.issubset(tables_after_up)


def test_seed_twice_without_duplicates(test_engine) -> None:
    db_url = _get_test_db_url()
    command.upgrade(_alembic_config(db_url), "head")
    with test_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )

    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    with SessionLocal() as session:
        first = seed_hotels_and_rooms(session)
        assert first == {
            "hotels_created": 1,
            "room_types_created": 2,
            "rooms_created": 12,
        }

        second = seed_hotels_and_rooms(session)
        assert second == {
            "hotels_created": 0,
            "room_types_created": 0,
            "rooms_created": 0,
        }

        assert session.scalar(select(func.count()).select_from(Hotel)) == 1
        assert session.scalar(select(func.count()).select_from(RoomType)) == 2
        assert session.scalar(select(func.count()).select_from(Room)) == 12


def test_database_constraints_and_cross_tenant_isolation(test_engine) -> None:
    db_url = _get_test_db_url()
    command.upgrade(_alembic_config(db_url), "head")
    with test_engine.begin() as conn:
        conn.execute(
            text(
                "TRUNCATE TABLE agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, guests, memberships, rooms, room_types, hotels CASCADE"
            )
        )

    SessionLocal = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    with SessionLocal() as session:
        hotel_a = Hotel(name="Hotel Alpha", slug="hotel-alpha")
        hotel_b = Hotel(name="Hotel Beta", slug="hotel-beta")
        session.add_all([hotel_a, hotel_b])
        session.commit()

        rt_a = RoomType(
            hotel_id=hotel_a.id,
            name="Standard",
            capacity=2,
            nightly_rate_paise=300000,
        )
        rt_b = RoomType(
            hotel_id=hotel_b.id,
            name="Standard",
            capacity=2,
            nightly_rate_paise=400000,
        )
        session.add_all([rt_a, rt_b])
        session.commit()

        # Same room number across different hotels is valid
        room_a_101 = Room(hotel_id=hotel_a.id, type_id=rt_a.id, number="101")
        room_b_101 = Room(hotel_id=hotel_b.id, type_id=rt_b.id, number="101")
        session.add_all([room_a_101, room_b_101])
        session.commit()

        # 1. Duplicate hotel slug rejected
        with pytest.raises(IntegrityError):
            session.add(Hotel(name="Duplicate Alpha", slug="hotel-alpha"))
            session.flush()
        session.rollback()

        # 2. Duplicate room number within same hotel rejected
        with pytest.raises(IntegrityError):
            session.add(Room(hotel_id=hotel_a.id, type_id=rt_a.id, number="101"))
            session.flush()
        session.rollback()

        # 3. Cross-tenant reference rejected by composite FK (Room in Hotel B -> RoomType in Hotel A)
        with pytest.raises(IntegrityError):
            session.add(Room(hotel_id=hotel_b.id, type_id=rt_a.id, number="102"))
            session.flush()
        session.rollback()

        # 4. Invalid operational_status rejected
        with pytest.raises(IntegrityError):
            session.add(
                Room(
                    hotel_id=hotel_a.id,
                    type_id=rt_a.id,
                    number="103",
                    operational_status="broken",
                )
            )
            session.flush()
        session.rollback()

        # 5. Non-positive capacity rejected
        with pytest.raises(IntegrityError):
            session.add(
                RoomType(
                    hotel_id=hotel_a.id,
                    name="Invalid Cap",
                    capacity=0,
                    nightly_rate_paise=100000,
                )
            )
            session.flush()
        session.rollback()

        # 6. Negative nightly rate rejected
        with pytest.raises(IntegrityError):
            session.add(
                RoomType(
                    hotel_id=hotel_a.id,
                    name="Invalid Rate",
                    capacity=1,
                    nightly_rate_paise=-1,
                )
            )
            session.flush()
        session.rollback()
