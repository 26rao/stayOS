"""Idempotent synthetic seed script for initial hotel, room types, and rooms."""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db import models as _all_models  # noqa: F401
from app.db.session import get_session_factory
from app.modules.auth.models import STAFF_ROLES, Membership
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem, MenuItem, Recipe
from app.modules.reservations.models import Guest, Reservation
from app.rag.models import KnowledgeDocument
from app.rag.providers import get_rag_provider
from app.rag.service import ingest_knowledge_document

DEMO_ALLOWED_ENVS = frozenset({"development", "demo", "staging", "test"})

DEMO_ROLE_USER_IDS: dict[str, uuid.UUID] = {
    role: uuid.uuid5(uuid.NAMESPACE_DNS, f"stayos-demo-{role}@banyan.example")
    for role in STAFF_ROLES
}

FICTIONAL_HOTEL = {
    "name": "The Banyan Courtyard (Demo)",
    "slug": "banyan-courtyard-demo",
    "timezone": "Asia/Kolkata",
    "currency": "INR",
    "active": True,
}

FICTIONAL_ROOM_TYPES = [
    {"name": "Standard", "capacity": 2, "nightly_rate_paise": 350000},
    {"name": "Deluxe", "capacity": 3, "nightly_rate_paise": 550000},
]

FICTIONAL_ROOMS = [
    *[("101", "Standard"), ("102", "Standard"), ("103", "Standard")],
    *[("104", "Standard"), ("105", "Standard"), ("106", "Standard")],
    *[("201", "Deluxe"), ("202", "Deluxe"), ("203", "Deluxe")],
    *[("204", "Deluxe"), ("205", "Deluxe"), ("206", "Deluxe")],
]


def seed_hotels_and_rooms(session: Session) -> dict[str, int]:
    """Insert synthetic hotel, room types, and rooms idempotently."""
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
    )
    created_hotels = 0
    if hotel is None:
        hotel = Hotel(**FICTIONAL_HOTEL)
        session.add(hotel)
        session.flush()
        created_hotels = 1

    type_by_name: dict[str, RoomType] = {
        rt.name: rt
        for rt in session.scalars(
            select(RoomType).where(RoomType.hotel_id == hotel.id)
        )
    }
    created_types = 0
    for rt_spec in FICTIONAL_ROOM_TYPES:
        if rt_spec["name"] not in type_by_name:
            rt = RoomType(hotel_id=hotel.id, **rt_spec)
            session.add(rt)
            type_by_name[rt.name] = rt
            created_types += 1
    session.flush()

    existing_numbers = set(
        session.scalars(select(Room.number).where(Room.hotel_id == hotel.id))
    )
    created_rooms = 0
    for number, type_name in FICTIONAL_ROOMS:
        if number not in existing_numbers:
            session.add(
                Room(
                    hotel_id=hotel.id,
                    type_id=type_by_name[type_name].id,
                    number=number,
                    operational_status="ready",
                )
            )
            existing_numbers.add(number)
            created_rooms += 1

    session.commit()
    return {
        "hotels_created": created_hotels,
        "room_types_created": created_types,
        "rooms_created": created_rooms,
    }


FICTIONAL_INVENTORY = [
    {"name": "Filter Coffee Beans", "unit": "kg", "quantity": Decimal("5.000"), "reorder_threshold": Decimal("1.000")},
    {"name": "Bread Loaves", "unit": "pcs", "quantity": Decimal("20.000"), "reorder_threshold": Decimal("5.000")},
    {"name": "Basmati Rice", "unit": "kg", "quantity": Decimal("10.000"), "reorder_threshold": Decimal("2.000")},
]

FICTIONAL_MENU = [
    {"name": "Masala Chai & Filter Coffee Combo", "price_paise": 18000, "available": True, "recipe": [("Filter Coffee Beans", Decimal("0.050"))]},
    {"name": "Club Sandwich", "price_paise": 32000, "available": True, "recipe": [("Bread Loaves", Decimal("0.250"))]},
    {"name": "Vegetable Biryani", "price_paise": 45000, "available": True, "recipe": [("Basmati Rice", Decimal("0.250"))]},
]


def seed_menu_and_inventory(session: Session) -> dict[str, int]:
    """Idempotently seed synthetic menu items, inventory items, and recipes for the demo hotel."""
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
    )
    if hotel is None:
        return {"inventory_created": 0, "menu_items_created": 0, "recipes_created": 0}

    inv_by_name = {
        item.name: item
        for item in session.scalars(
            select(InventoryItem).where(InventoryItem.hotel_id == hotel.id)
        )
    }
    inv_created = 0
    for spec in FICTIONAL_INVENTORY:
        if spec["name"] not in inv_by_name:
            item = InventoryItem(hotel_id=hotel.id, **spec)
            session.add(item)
            inv_by_name[item.name] = item
            inv_created += 1
    session.flush()

    menu_by_name = {
        m.name: m
        for m in session.scalars(select(MenuItem).where(MenuItem.hotel_id == hotel.id))
    }
    menu_created = 0
    recipes_created = 0
    for m_spec in FICTIONAL_MENU:
        if m_spec["name"] not in menu_by_name:
            menu_item = MenuItem(
                hotel_id=hotel.id,
                name=m_spec["name"],
                price_paise=m_spec["price_paise"],
                available=m_spec["available"],
            )
            session.add(menu_item)
            session.flush()
            menu_by_name[menu_item.name] = menu_item
            menu_created += 1
        else:
            menu_item = menu_by_name[m_spec["name"]]

        existing_recipes = set(
            session.scalars(
                select(Recipe.inventory_item_id).where(
                    Recipe.hotel_id == hotel.id,
                    Recipe.menu_item_id == menu_item.id,
                )
            )
        )
        for inv_name, qty_per_item in m_spec["recipe"]:
            inv_item = inv_by_name[inv_name]
            if inv_item.id not in existing_recipes:
                session.add(
                    Recipe(
                        hotel_id=hotel.id,
                        menu_item_id=menu_item.id,
                        inventory_item_id=inv_item.id,
                        quantity_per_item=qty_per_item,
                    )
                )
                recipes_created += 1

    session.commit()
    return {
        "inventory_created": inv_created,
        "menu_items_created": menu_created,
        "recipes_created": recipes_created,
    }


def _build_minimal_pdf(pages_text: list[str]) -> bytes:
    """Build deterministic uncompressed PDF 1.4 bytes extractable by pypdf."""
    def _escape_pdf_str(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    objects: list[bytes] = []
    num_pages = len(pages_text)
    page_ids = [4 + 2 * i for i in range(num_pages)]

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    kids_str = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects.append(
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {num_pages} >>\nendobj\n".encode(
            "ascii"
        )
    )
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    )

    for idx, page_txt in enumerate(pages_text):
        page_obj_id = 4 + 2 * idx
        content_obj_id = page_obj_id + 1
        stream_str = f"BT /F1 12 Tf 72 720 Td ({_escape_pdf_str(page_txt)}) Tj ET"
        stream_bytes = stream_str.encode("latin-1")
        objects.append(
            f"{page_obj_id} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_obj_id} 0 R >>\nendobj\n".encode(
                "ascii"
            )
        )
        objects.append(
            f"{content_obj_id} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode(
                "ascii"
            )
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(out))
        out.extend(obj)

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    return bytes(out)


FICTIONAL_POLICY_PDFS = [
    {
        "title": "Guest Stay Policies & Check-in Guide",
        "filename": "banyan-stay-policies.pdf",
        "pages": [
            "The Banyan Courtyard (Demo) Check-in starts at 2:00 PM IST and check-out is at 11:00 AM IST. Late check-out until 1:00 PM is subject to room availability.",
            "Quiet hours in the courtyard are 10:30 PM to 6:30 AM. Smoking is prohibited inside guest rooms; designated courtyard seating is available.",
        ],
    },
    {
        "title": "Dining, Wi-Fi & Housekeeping Guide",
        "filename": "banyan-dining-and-amenities.pdf",
        "pages": [
            "Breakfast is served daily from 7:30 AM to 10:30 AM in the courtyard pavilion. Room service orders run from 7:00 AM until 10:30 PM.",
            "Complimentary Wi-Fi network BanyanGuest covers all rooms. Extra bath towels, pillows, and daily housekeeping requests can be placed anytime via the guest portal.",
        ],
    },
]


def seed_demo_roles(session: Session) -> dict[str, int]:
    """Ensure fictional staff role memberships (owner/reception/kitchen/housekeeping/maintenance) exist."""
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
    )
    if hotel is None:
        return {"roles_created": 0}

    created = 0
    for role, user_id in DEMO_ROLE_USER_IDS.items():
        existing = session.scalar(
            select(Membership).where(
                Membership.hotel_id == hotel.id,
                Membership.auth_user_id == user_id,
            )
        )
        if existing is None:
            session.add(
                Membership(
                    hotel_id=hotel.id,
                    auth_user_id=user_id,
                    role=role,
                    active=True,
                )
            )
            created += 1
        elif existing.role != role or not existing.active:
            existing.role = role
            existing.active = True
    session.commit()
    return {"roles_created": created}


def seed_policy_documents(
    session: Session,
    *,
    settings: Settings | None = None,
    documents: list[dict] | None = None,
    owner_user_id: uuid.UUID | None = None,
    commit: bool = True,
) -> dict[str, int]:
    """Idempotently ingest synthetic hotel policy PDFs into the hotel knowledge base."""
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
    )
    if hotel is None:
        return {"documents_created": 0}

    cfg = settings or get_settings()
    provider = get_rag_provider(cfg)
    owner_id = owner_user_id or DEMO_ROLE_USER_IDS["owner"]
    created = 0
    for doc_spec in FICTIONAL_POLICY_PDFS if documents is None else documents:
        pdf_bytes = _build_minimal_pdf(doc_spec["pages"])
        sha = hashlib.sha256(pdf_bytes).hexdigest()
        existing = session.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.hotel_id == hotel.id,
                KnowledgeDocument.title == doc_spec["title"],
                KnowledgeDocument.content_sha256 == sha,
                KnowledgeDocument.embedding_model_version == provider.model_version,
                KnowledgeDocument.status == "ready",
            )
        )
        if existing is not None:
            continue
        ingest_knowledge_document(
            session,
            hotel_id=hotel.id,
            actor_auth_user_id=owner_id,
            actor_role="owner",
            title=doc_spec["title"],
            filename=doc_spec["filename"],
            content_type="application/pdf",
            raw_bytes=pdf_bytes,
            settings=cfg,
            commit=commit,
        )
        created += 1
    return {"documents_created": created}


def seed_demo_reservations(
    session: Session,
    *,
    reference_date: date | None = None,
) -> dict[str, int]:
    """Seed synthetic historical and upcoming reservations while leaving Room 203 free for live demo."""
    hotel = session.scalar(
        select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
    )
    if hotel is None:
        return {"reservations_created": 0}

    today = reference_date or date.today()
    rooms = {
        r.number: r
        for r in session.scalars(select(Room).where(Room.hotel_id == hotel.id))
    }
    rate_by_type_id = {
        rt.id: rt.nightly_rate_paise
        for rt in session.scalars(select(RoomType).where(RoomType.hotel_id == hotel.id))
    }
    specs = [
        {
            "booking_reference": "STY-DEMO-101",
            "room_number": "101",
            "guest_name": "Kavya Nair (Demo)",
            "guest_email": "kavya.demo@example.com",
            "arrival_date": today - timedelta(days=4),
            "departure_date": today - timedelta(days=2),
            "guests_count": 2,
            "status": "checked_out",
        },
        {
            "booking_reference": "STY-DEMO-102",
            "room_number": "102",
            "guest_name": "Rohan Deshmukh (Demo)",
            "guest_email": "rohan.demo@example.com",
            "arrival_date": today,
            "departure_date": today + timedelta(days=2),
            "guests_count": 1,
            "status": "confirmed",
        },
        {
            "booking_reference": "STY-DEMO-201",
            "room_number": "201",
            "guest_name": "Meera Krishnan (Demo)",
            "guest_email": "meera.demo@example.com",
            "arrival_date": today + timedelta(days=1),
            "departure_date": today + timedelta(days=3),
            "guests_count": 2,
            "status": "confirmed",
        },
    ]

    created = 0
    for spec in specs:
        existing = session.scalar(
            select(Reservation).where(
                Reservation.hotel_id == hotel.id,
                Reservation.booking_reference == spec["booking_reference"],
            )
        )
        if existing is not None:
            continue
        room = rooms.get(spec["room_number"])
        if room is None:
            continue
        guest = Guest(
            hotel_id=hotel.id,
            name=spec["guest_name"],
            email=spec["guest_email"],
        )
        session.add(guest)
        session.flush()
        session.add(
            Reservation(
                hotel_id=hotel.id,
                guest_id=guest.id,
                room_id=room.id,
                arrival_date=spec["arrival_date"],
                departure_date=spec["departure_date"],
                guests_count=spec["guests_count"],
                status=spec["status"],
                nightly_rate_snapshot=rate_by_type_id[room.type_id],
                booking_reference=spec["booking_reference"],
                idempotency_key=f"seed:{spec['booking_reference']}",
            )
        )
        created += 1
    session.commit()
    return {"reservations_created": created}


def seed_demo_dataset(
    session: Session,
    *,
    settings: Settings | None = None,
    owner_user_id: uuid.UUID | None = None,
    reference_date: date | None = None,
) -> dict[str, int]:
    """Run the full idempotent T16 demo seed: 12 rooms, roles, menu, inventory, policy PDFs, reservations."""
    room_counts = seed_hotels_and_rooms(session)
    role_counts = seed_demo_roles(session)
    menu_counts = seed_menu_and_inventory(session)
    doc_counts = seed_policy_documents(session, settings=settings)
    res_counts = seed_demo_reservations(session, reference_date=reference_date)
    if owner_user_id is not None:
        onboard_hotel_member(
            session,
            hotel_slug=FICTIONAL_HOTEL["slug"],
            auth_user_id=owner_user_id,
            role="owner",
        )
    return {
        **room_counts,
        **role_counts,
        **menu_counts,
        **doc_counts,
        **res_counts,
    }


def reset_demo_environment(
    session: Session,
    *,
    settings: Settings | None = None,
    hotel_slug: str = FICTIONAL_HOTEL["slug"],
    owner_user_id: uuid.UUID | None = None,
) -> dict[str, int]:
    """Wipe and re-seed only the demo hotel, strictly forbidden when APP_ENV=production."""
    cfg = settings or get_settings()
    env_name = cfg.app_env.strip().lower()
    if env_name not in DEMO_ALLOWED_ENVS:
        raise RuntimeError(
            f"Demo reset is restricted to {sorted(DEMO_ALLOWED_ENVS)}; refused in APP_ENV={cfg.app_env!r}"
        )

    hotel = session.scalar(select(Hotel).where(Hotel.slug == hotel_slug))
    if hotel is not None:
        # Delete scoped demo rows in reverse FK order so non-demo tenants (if any) stay untouched.
        scoped_tables = (
            "agent_actions",
            "agent_runs",
            "document_chunks",
            "knowledge_documents",
            "feedbacks",
            "feedback_tokens",
            "audit_logs",
            "payments",
            "invoice_lines",
            "invoices",
            "notifications",
            "outbox_events",
            "staff_tasks",
            "service_requests",
            "order_items",
            "orders",
            "recipes",
            "inventory_movements",
            "inventory_items",
            "menu_items",
            "guest_sessions",
            "stays",
            "reservations",
            "guests",
            "memberships",
            "rooms",
            "room_types",
        )
        for tbl in scoped_tables:
            session.execute(
                text(f"DELETE FROM {tbl} WHERE hotel_id = :hid"),
                {"hid": hotel.id},
            )
        session.execute(delete(Hotel).where(Hotel.id == hotel.id))
        session.commit()

    return seed_demo_dataset(
        session,
        settings=cfg,
        owner_user_id=owner_user_id,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed synthetic StayOS hotel data.")
    parser.add_argument(
        "--owner-user-id",
        default=os.getenv("SEED_OWNER_AUTH_USER_ID", "").strip(),
        help="Optional Supabase Auth user UUID to onboard as owner of the demo hotel.",
    )
    parser.add_argument(
        "--basic-only",
        action="store_true",
        help="Seed only hotel, rooms, menu, and inventory (skip demo reservations and policy PDFs).",
    )
    args = parser.parse_args()

    owner_uuid = uuid.UUID(args.owner_user_id) if args.owner_user_id else None
    session = get_session_factory()()
    try:
        if args.basic_only:
            counts = seed_hotels_and_rooms(session)
            menu_counts = seed_menu_and_inventory(session)
            if owner_uuid is not None:
                onboard_hotel_member(
                    session,
                    hotel_slug=FICTIONAL_HOTEL["slug"],
                    auth_user_id=owner_uuid,
                    role="owner",
                )
            print(f"Basic seed complete: {counts} | menu/inventory: {menu_counts}")
        else:
            summary = seed_demo_dataset(session, owner_user_id=owner_uuid)
            print(f"Full demo seed complete: {summary}")
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
