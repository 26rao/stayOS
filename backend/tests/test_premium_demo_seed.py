from datetime import date, timedelta
from uuid import NAMESPACE_URL, uuid5

import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.premium_demo_data import MENU, ROOM_NUMBERS, build_schedule, dry_run, fixture_rows
from app.db import premium_demo_seed
from app.db.seed import FICTIONAL_HOTEL, FICTIONAL_POLICY_PDFS, FICTIONAL_ROOMS, FICTIONAL_ROOM_TYPES, seed_policy_documents
from app.modules.analytics.models import Feedback
from app.modules.automation.models import Notification
from app.modules.billing.models import Invoice, InvoiceLine, Payment
from app.modules.auth.models import Membership
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import ServiceRequest, StaffTask
from app.modules.orders.models import Order, OrderItem
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay
from app.rag.service import query_hotel_knowledge


def test_seed_refuses_test_connection_through_a_different_supabase_endpoint():
    config = Settings(
        app_env="demo",
        database_url="postgresql://postgres@db.synthetic-project.supabase.co:5432/postgres",
        test_database_url="postgresql://postgres.synthetic-project@aws.pooler.supabase.com:6543/postgres",
    )
    with pytest.raises(ValueError, match="must differ from TEST_DATABASE_URL"):
        premium_demo_seed.check_target(config)


def test_premium_demo_builds_reproducible_relationships_and_ledger():
    as_of = date(2026, 12, 16)
    blocked = [("201", as_of - timedelta(days=2), as_of + timedelta(days=3))]
    schedule = build_schedule(as_of, blocked)
    assert schedule == build_schedule(as_of, blocked)
    assert all(item.number != "203" for item in schedule if item.status != "checked_out")
    for room in ROOM_NUMBERS:
        periods = [(start, end) for number, start, end in blocked if number == room]
        periods += [(booking.arrival, booking.departure) for booking in schedule if booking.number == room]
        sorted_periods = sorted(periods)
        assert all(last <= first for (_, last), (first, _) in zip(sorted_periods, sorted_periods[1:]))

    rooms = {number: (uuid5(NAMESPACE_URL, number), 2, 350000) for number in ROOM_NUMBERS}
    menu = [(uuid5(NAMESPACE_URL, name), price) for name, price, _ in MENU]
    team = {key: uuid5(NAMESPACE_URL, key) for key in ("housekeeping", "maintenance")}
    data = fixture_rows(NAMESPACE_URL, as_of, schedule, rooms, menu, team, uuid5(NAMESPACE_URL, "owner"))
    assert len(data[Guest]) == 80
    assert len(data[Reservation]) == 120
    assert sum(stay["checked_out_at"] is None for stay in data[Stay]) == 6
    assert all(stay["checked_out_at"] is None or stay["checked_in_at"] < stay["checked_out_at"] for stay in data[Stay])
    assert len(data[Invoice]) == 90
    assert len(data[Feedback]) == 40
    assert len(data[Notification]) == 30
    assert {note["channel"] for note in data[Notification]} == {"in_app"}
    assert len(data[ServiceRequest]) == len(data[StaffTask]) == 50
    assert all(task["assigned_membership_id"] == team[task["department"]] for task in data[StaffTask] if task["status"] != "pending")
    assert len([task for task in data[StaffTask] if task["department"] == "housekeeping"]) == 35
    for order in data[Order]:
        assert order["total_paise"] == sum(item["unit_price_snapshot"] * item["quantity"] for item in data[OrderItem] if item["order_id"] == order["id"])
    for invoice in data[Invoice]:
        assert invoice["total_paise"] == sum(line["amount_paise"] for line in data[InvoiceLine] if line["invoice_id"] == invoice["id"])
        payments = [payment for payment in data[Payment] if payment["invoice_id"] == invoice["id"]]
        assert sum(payment["amount_paise"] for payment in payments) == (invoice["total_paise"] if invoice["status"] == "paid" else 0)
    assert dry_run(as_of) == dry_run(as_of)


def test_premium_demo_applies_once_against_postgres(migrated_test_engine, monkeypatch):
    accounts = {role: uuid5(NAMESPACE_URL, role) for role in premium_demo_seed.DEMO_ACCOUNT_EMAILS}

    def verify_fixture_accounts(_session, candidate_accounts):
        assert candidate_accounts == accounts

    monkeypatch.setattr(premium_demo_seed, "check_auth_accounts", verify_fixture_accounts)
    fastembed = Settings(rag_embedding_provider="fastembed", rag_embedding_model="sentence-transformers/all-MiniLM-L6-v2")
    premium_demo_seed.prewarm_fastembed(fastembed)
    with Session(migrated_test_engine) as session:
        hotel = Hotel(**FICTIONAL_HOTEL)
        session.add(hotel)
        session.flush()
        types = {spec["name"]: RoomType(hotel_id=hotel.id, **spec) for spec in FICTIONAL_ROOM_TYPES}
        session.add_all(types.values())
        session.flush()
        session.add_all([Room(hotel_id=hotel.id, number=number, type_id=types[kind].id) for number, kind in FICTIONAL_ROOMS])
        session.add_all([Membership(hotel_id=hotel.id, auth_user_id=user, role=role, active=True) for role, user in accounts.items()])
        session.flush()

        as_of = date(2026, 12, 16)
        result = premium_demo_seed.apply_operations(session, hotel, as_of, accounts)
        assert result["inserted"]["reservations"] == 120
        assert premium_demo_seed.apply_operations(session, hotel, as_of, accounts)["already_seeded"] is True
        snapshot = premium_demo_seed.counts(session, hotel)
        assert snapshot["room_types"] == 3
        assert snapshot["active_stays"] == 6
        assert snapshot["reservations"] == 120
        assert snapshot["invoices"] == 90
        seed_policy_documents(session, documents=FICTIONAL_POLICY_PDFS, settings=Settings(), commit=False)
        assert premium_demo_seed.seed_knowledge(session, hotel, fastembed, accounts)["documents_created"] == 8
        assert premium_demo_seed.seed_knowledge(session, hotel, fastembed, accounts)["documents_created"] == 0
        versions = premium_demo_seed.counts(session, hotel)["knowledge_versions"]
        assert {row["model"]: row["count"] for row in versions if row["status"] == "ready"} == {
            "fastembed/all-MiniLM-L6-v2-384": 8,
        }
        answer = query_hotel_knowledge(session, hotel_id=hotel.id, query="When is breakfast served?", settings=fastembed)
        assert not answer.abstained
        assert any("7:30" in citation.snippet for citation in answer.citations)
        session.rollback()


def test_one_arrival_journey_is_read_only_until_apply_and_replays(migrated_test_engine):
    from sqlalchemy import func, select

    from app.db.premium_demo_journey import apply_journey, plan_journey
    from app.modules.reservations.models import Guest, Reservation

    with Session(migrated_test_engine) as session:
        hotel = Hotel(**FICTIONAL_HOTEL)
        session.add(hotel)
        session.flush()
        deluxe = RoomType(hotel_id=hotel.id, name="Deluxe", capacity=3, nightly_rate_paise=550000)
        session.add(deluxe)
        session.flush()
        session.add(Room(hotel_id=hotel.id, type_id=deluxe.id, number="203", operational_status="ready"))
        session.commit()
        day = date(2027, 1, 5)
        dry = plan_journey(session, hotel, day)
        assert dry["room"] == "203" and dry["new_reservations"] == 1
        assert session.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel.id)) == 0
        assert apply_journey(session, hotel, day, "203")["action"] == "created_arrival"
        assert apply_journey(session, hotel, day, "203")["action"] == "already_seeded"
        assert session.scalar(select(func.count(Reservation.id)).where(Reservation.hotel_id == hotel.id)) == 1
        assert session.scalar(select(func.count(Guest.id)).where(Guest.hotel_id == hotel.id)) == 1
