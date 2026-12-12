"""Idempotent synthetic seed script for initial hotel, room types, and rooms."""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from decimal import Decimal
from pathlib import Path

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import models as _all_models  # noqa: F401
from app.db.session import get_session_factory
from app.modules.auth.service import onboard_hotel_member
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.orders.models import InventoryItem, MenuItem, Recipe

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


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed synthetic StayOS hotel data.")
    parser.add_argument(
        "--owner-user-id",
        default=os.getenv("SEED_OWNER_AUTH_USER_ID", "").strip(),
        help="Optional Supabase Auth user UUID to onboard as owner of the demo hotel.",
    )
    args = parser.parse_args()

    session = get_session_factory()()
    try:
        counts = seed_hotels_and_rooms(session)
        menu_counts = seed_menu_and_inventory(session)
        print(f"Seed complete: {counts} | menu/inventory: {menu_counts}")
        if args.owner_user_id:
            owner_uuid = uuid.UUID(args.owner_user_id)
            membership = onboard_hotel_member(
                session,
                hotel_slug=FICTIONAL_HOTEL["slug"],
                auth_user_id=owner_uuid,
                role="owner",
            )
            print(
                f"Owner onboarded: hotel_id={membership.hotel_id} role={membership.role}"
            )
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
