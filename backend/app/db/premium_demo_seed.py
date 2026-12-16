"""Inspect, onboard, and seed the Banyan demo without resetting application data."""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, insert, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import models as _all_models  # noqa: F401
from app.db.premium_demo_data import (
    BOOKINGS, MENU, RECIPE_AMOUNT, ROOM_NUMBERS, STOCK_NAMES, build_schedule, dry_run, fixture_rows,
)
from app.db.seed import FICTIONAL_HOTEL, FICTIONAL_POLICY_PDFS, _build_minimal_pdf, seed_policy_documents
from app.db.session import get_session_factory
from app.modules.analytics.models import Feedback
from app.modules.auth.models import Membership, STAFF_ROLES
from app.modules.auth.service import onboard_hotel_member
from app.modules.automation.models import Notification
from app.modules.billing.models import Invoice, Payment
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.operations.models import ServiceRequest, StaffTask
from app.modules.orders.models import InventoryItem, MenuItem, Order, Recipe
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay
from app.rag.models import KnowledgeDocument
from app.rag.providers import get_rag_provider

SLUG = FICTIONAL_HOTEL["slug"]
DEMO_ACCOUNT_EMAILS = {role: f"{role}@stayos.example" for role in STAFF_ROLES}
MORE_POLICIES = (
    ("Room Service Menu", "room-service-menu", "The Banyan Courtyard serves Cardamom Chai, Club Sandwich, Paneer Tikka, Vegetable Biryani and other items through the guest dining menu. Check the live menu for current prices and availability. Paid orders require explicit confirmation."),
    ("Wi-Fi and Facilities", "wifi-and-facilities", "Select the BanyanGuest Wi-Fi network in your room. Ask reception for help connecting. Courtyard seating and the reading room are available to checked-in guests until quiet hours begin at 10:30 PM."),
    ("Housekeeping Services", "housekeeping-services", "For room cleaning, towels, pillows or amenities, open Housekeeping in the guest portal. If you prefer an afternoon room refresh, add the preferred time in your request."),
    ("Cancellation and Refund Policy", "cancellations", "For the fictional demo, contact reception with your booking reference to request a cancellation. Any eligible refund depends on the original reservation terms. The demo does not take a real payment."),
    ("Courtyard Neighbourhood Guide", "local-travel", "This fictional property is set near a heritage market and a riverside walking path. Ask reception for current opening hours and accessible transport options. The guide does not provide live traffic or ticket information."),
    ("Frequently Asked Stay Questions", "stay-faq", "Access the guest portal using the stay credential supplied by reception. Use Dining to see available dishes and Activity to track requests. View your folio from the Stay screen or ask reception to review it at checkout."),
)


def database_identity(url: str) -> tuple:
    parsed = make_url(url)
    host = (parsed.host or "").lower()
    user = parsed.username or ""
    if host.startswith("db.") and host.endswith(".supabase.co"):
        return "supabase", host.split(".")[1], parsed.database
    if host.endswith(".pooler.supabase.com") and "." in user:
        return "supabase", user.rsplit(".", 1)[1], parsed.database
    if host in {"localhost", "127.0.0.1", "::1"}:
        host = "localhost"
    return host, parsed.port or 5432, parsed.database


def check_database_identity(settings: Settings) -> None:
    if not settings.normalized_database_url:
        raise ValueError("DATABASE_URL must identify the approved demo database")
    if settings.normalized_test_database_url and (
        database_identity(settings.normalized_database_url)
        == database_identity(settings.normalized_test_database_url)
    ):
        raise ValueError("The demo target must differ from TEST_DATABASE_URL")


def check_target(settings: Settings) -> None:
    check_database_identity(settings)
    if settings.app_env.lower().strip() not in {"development", "demo", "staging"}:
        raise ValueError("Premium demo writes require APP_ENV=development, demo, or staging")


def find_demo(session: Session, *, lock=False) -> Hotel:
    query = select(Hotel).where(Hotel.slug == SLUG)
    hotel = session.scalar(query.with_for_update() if lock else query)
    if not hotel or hotel.name not in {FICTIONAL_HOTEL["name"], "The Banyan Courtyard"}:
        raise ValueError(f"Initialize the fictional {SLUG} hotel with app.db.seed --basic-only")
    if not hotel.active or hotel.currency != "INR" or hotel.timezone != "Asia/Kolkata":
        raise ValueError("The seed expects an active INR demo hotel in Asia/Kolkata")
    return hotel


def counts(session: Session, hotel: Hotel) -> dict:
    models = (
        Room, RoomType, Membership, Guest, Reservation, Stay, MenuItem, InventoryItem, Order,
        ServiceRequest, StaffTask, Invoice, Payment, Feedback, KnowledgeDocument, Notification,
    )
    totals = {
        model.__tablename__: session.scalar(select(func.count()).select_from(model).where(model.hotel_id == hotel.id))
        for model in models
    }
    totals["active_stays"] = session.scalar(
        select(func.count()).select_from(Stay).where(Stay.hotel_id == hotel.id, Stay.checked_out_at.is_(None))
    )
    request_summary = session.execute(
        select(ServiceRequest.category, func.count()).where(ServiceRequest.hotel_id == hotel.id).group_by(ServiceRequest.category)
    )
    totals["requests_by_category"] = {category: count for category, count in request_summary}
    versions = session.execute(
        select(KnowledgeDocument.status, KnowledgeDocument.embedding_model_version, func.count())
        .where(KnowledgeDocument.hotel_id == hotel.id)
        .group_by(KnowledgeDocument.status, KnowledgeDocument.embedding_model_version)
        .order_by(KnowledgeDocument.status, KnowledgeDocument.embedding_model_version)
    )
    totals["knowledge_versions"] = [
        {"status": status, "model": model, "count": count} for status, model, count in versions
    ]
    return totals


def parse_accounts(values: list[str]) -> dict[str, uuid.UUID]:
    accounts = {}
    for value in values:
        role, separator, identifier = value.partition("=")
        if not separator or role not in DEMO_ACCOUNT_EMAILS or role in accounts:
            raise ValueError("Use --account ROLE=UUID once per supported role")
        accounts[role] = uuid.UUID(identifier)
    if len(set(accounts.values())) != len(accounts):
        raise ValueError("Use a distinct Supabase user for each demo role")
    return accounts


def check_auth_accounts(session: Session, accounts: dict[str, uuid.UUID]) -> None:
    for role, user_id in accounts.items():
        confirmed = session.scalar(text(
            "SELECT EXISTS (SELECT 1 FROM auth.users WHERE id = :user_id "
            "AND lower(email) = :email AND email_confirmed_at IS NOT NULL)"
        ), {"user_id": user_id, "email": DEMO_ACCOUNT_EMAILS[role]})
        if not confirmed:
            raise ValueError(f"Create and confirm the Supabase Auth account for {DEMO_ACCOUNT_EMAILS[role]} first")


def verified_memberships(session: Session, hotel: Hotel, accounts: dict[str, uuid.UUID]) -> dict:
    if accounts.keys() != DEMO_ACCOUNT_EMAILS.keys():
        raise ValueError("Provide the six confirmed Supabase Auth UUIDs using --account ROLE=UUID")
    check_auth_accounts(session, accounts)
    memberships = {
        member.role: member.id for member in session.scalars(select(Membership).where(
            Membership.hotel_id == hotel.id, Membership.active.is_(True),
            Membership.auth_user_id.in_(accounts.values()),
        )) if accounts.get(member.role) == member.auth_user_id
    }
    if memberships.keys() != accounts.keys():
        raise ValueError("Run --onboard for the six demo accounts before applying fixtures")
    return memberships


def seed_catalog(session: Session, hotel: Hotel) -> list[tuple[uuid.UUID, int]]:
    stock = {item.name: item for item in session.scalars(
        select(InventoryItem).where(InventoryItem.hotel_id == hotel.id, InventoryItem.name.in_(STOCK_NAMES))
    )}
    menu = {item.name: item for item in session.scalars(
        select(MenuItem).where(MenuItem.hotel_id == hotel.id, MenuItem.name.in_([name for name, _, _ in MENU]))
    )}
    for i, name in enumerate(STOCK_NAMES):
        if name not in stock:
            item = InventoryItem(hotel_id=hotel.id, name=name, unit="kg" if i < len(MENU) else "pcs",
                                 quantity=Decimal("1.000") if i % 7 == 0 else Decimal(8 + i % 8),
                                 reorder_threshold=Decimal("2.000"))
            stock[name] = item
            session.add(item)
    for name, price, _ in MENU:
        if name not in menu:
            menu[name] = MenuItem(hotel_id=hotel.id, name=name, price_paise=price, available=True)
            session.add(menu[name])
    session.flush()
    with_recipes = set(session.scalars(select(Recipe.menu_item_id).where(
        Recipe.hotel_id == hotel.id, Recipe.menu_item_id.in_([item.id for item in menu.values()]),
    )))
    for name, _, ingredient in MENU:
        if menu[name].id not in with_recipes:
            session.add(Recipe(hotel_id=hotel.id, menu_item_id=menu[name].id,
                               inventory_item_id=stock[ingredient].id, quantity_per_item=RECIPE_AMOUNT))
    return [(menu[name].id, menu[name].price_paise) for name, _, _ in MENU]


def apply_operations(session: Session, hotel: Hotel, as_of: date, accounts: dict[str, uuid.UUID]) -> dict:
    members = verified_memberships(session, hotel, accounts)
    seeded_references = list(session.scalars(select(Reservation.booking_reference).where(
        Reservation.hotel_id == hotel.id, Reservation.booking_reference.like("BANYANP-%"),
    )))
    if seeded_references:
        prefix = f"BANYANP-{as_of:%Y%m%d}-"
        if len(seeded_references) == sum(BOOKINGS.values()) and all(ref.startswith(prefix) for ref in seeded_references):
            return {"already_seeded": True, "as_of": as_of.isoformat()}
        raise ValueError("A different or incomplete premium dataset exists. Keep the existing data and inspect the demo first.")

    room_rows = session.execute(
        select(Room, RoomType)
        .join(RoomType, (Room.type_id == RoomType.id) & (Room.hotel_id == RoomType.hotel_id))
        .where(Room.hotel_id == hotel.id)
        .order_by(Room.number)
        .with_for_update(of=Room)
    ).all()
    if {room.number for room, _ in room_rows} != set(ROOM_NUMBERS):
        raise ValueError("This seed expects the 12 known Banyan demo room numbers")

    reserved = [tuple(row) for row in session.execute(
        select(Room.number, Reservation.arrival_date, Reservation.departure_date)
        .join(Room, (Reservation.room_id == Room.id) & (Reservation.hotel_id == Room.hotel_id))
        .where(Reservation.hotel_id == hotel.id, Reservation.status != "cancelled")
    )]
    suite_name = "Courtyard Suite"
    types = {room_type.name for _, room_type in room_rows}
    if types not in ({"Standard", "Deluxe"}, {"Standard", "Deluxe", suite_name}):
        raise ValueError("The room catalogue differs from the supported Banyan demo")
    suite = session.scalar(select(RoomType).where(RoomType.hotel_id == hotel.id, RoomType.name == suite_name))
    if suite is None:
        occupied = {number for number, _, departure in reserved if departure > as_of}
        candidates = [room for room, kind in room_rows if room.number in {"205", "206"} and kind.name == "Deluxe"]
        if len(candidates) != 2 or any(room.number in occupied for room in candidates):
            raise ValueError("Rooms 205 and 206 must be free of current and upcoming reservations to configure suites")
        suite = RoomType(hotel_id=hotel.id, name=suite_name, capacity=4, nightly_rate_paise=725000)
        session.add(suite)
        session.flush()
        for room in candidates:
            room.type_id = suite.id
        room_rows = [(room, suite if room in candidates else kind) for room, kind in room_rows]

    rooms = {room.number: (room.id, kind.capacity, kind.nightly_rate_paise) for room, kind in room_rows}
    unavailable = [(room.number, as_of - timedelta(days=3), as_of + timedelta(days=31))
                   for room, _ in room_rows if room.operational_status != "ready"]
    schedule = build_schedule(as_of, reserved + unavailable)
    menu = seed_catalog(session, hotel)
    rows = fixture_rows(hotel.id, as_of, schedule, rooms, menu, members, accounts["owner"])
    for model, records in rows.items():
        if records:
            session.execute(insert(model), records)
    session.flush()
    return {"as_of": as_of.isoformat(), "inserted": {model.__tablename__: len(records) for model, records in rows.items()}}


def seed_knowledge(session: Session, hotel: Hotel, settings: Settings, accounts: dict[str, uuid.UUID]) -> dict:
    verified_memberships(session, hotel, accounts)
    if settings.effective_embedding_provider != "fastembed":
        raise ValueError("Set RAG_EMBEDDING_PROVIDER=fastembed to ingest premium demo knowledge")
    provider = get_rag_provider(settings)
    documents = [*FICTIONAL_POLICY_PDFS, *(
        {"title": title, "filename": f"banyan-{key}.pdf", "pages": [content]}
        for title, key, content in MORE_POLICIES
    )]
    known = {
        doc["title"]: hashlib.sha256(_build_minimal_pdf(doc["pages"])).hexdigest()
        for doc in documents
    }
    ready_documents = session.scalars(select(KnowledgeDocument).where(
        KnowledgeDocument.hotel_id == hotel.id, KnowledgeDocument.status == "ready",
    ).with_for_update()).all()
    if any(known.get(doc.title) != doc.content_sha256 for doc in ready_documents):
        raise ValueError("A ready document differs from the known demo policies. Review it before replacing the demo library.")
    result = seed_policy_documents(
        session, settings=settings, documents=documents, owner_user_id=accounts["owner"], commit=False,
    )
    return {**result, "embedding_version": provider.model_version}


def prewarm_fastembed(settings: Settings) -> None:
    if settings.effective_embedding_provider != "fastembed":
        raise ValueError("Set RAG_EMBEDDING_PROVIDER=fastembed to ingest premium demo knowledge")
    vector = get_rag_provider(settings).embed(["The Banyan Courtyard fictional hotel guide"])[0]
    if len(vector) != settings.rag_embedding_dim:
        raise ValueError("FastEmbed returned an unexpected vector dimension")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for mode in ("dry-run", "inspect", "onboard", "apply", "knowledge"):
        modes.add_argument(f"--{mode}", action="store_true")
    parser.add_argument("--as-of", type=date.fromisoformat)
    parser.add_argument("--account", action="append", default=[], metavar="ROLE=UUID")
    args = parser.parse_args()
    if (args.dry_run or args.apply) and args.as_of is None:
        parser.error("--as-of YYYY-MM-DD is required for dry-run and apply")
    try:
        if args.dry_run:
            result = dry_run(args.as_of)
        else:
            settings = get_settings()
            accounts = parse_accounts(args.account)
            if args.inspect:
                check_database_identity(settings)
            else:
                check_target(settings)
            if args.knowledge:
                prewarm_fastembed(settings)
            with get_session_factory()() as session:
                if args.inspect:
                    session.execute(text("SET TRANSACTION READ ONLY"))
                    result = counts(session, find_demo(session))
                elif args.onboard:
                    if accounts.keys() != DEMO_ACCOUNT_EMAILS.keys():
                        raise ValueError("Supply all six demo accounts for controlled onboarding")
                    find_demo(session)
                    check_auth_accounts(session, accounts)
                    for role, user_id in accounts.items():
                        onboard_hotel_member(session, hotel_slug=SLUG, auth_user_id=user_id, role=role)
                    result = {"verified_demo_roles": sorted(accounts)}
                elif args.apply:
                    with session.begin():
                        result = apply_operations(session, find_demo(session, lock=True), args.as_of, accounts)
                else:
                    with session.begin():
                        result = seed_knowledge(session, find_demo(session, lock=True), settings, accounts)
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
