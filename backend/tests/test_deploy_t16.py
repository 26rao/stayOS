from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.db.seed import (
    DEMO_ROLE_USER_IDS,
    FICTIONAL_HOTEL,
    reset_demo_environment,
    seed_demo_dataset,
)
from app.modules.auth.models import STAFF_ROLES, Membership
from app.modules.hotels.models import Hotel, Room
from app.modules.orders.models import InventoryItem, MenuItem
from app.modules.reservations.models import Reservation
from app.rag.models import KnowledgeDocument
from app.rag.service import query_hotel_knowledge

_BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_full_demo_seed_idempotency_policy_rag_and_demo_reset_guard(
    migrated_test_engine,
) -> None:
    SessionLocal = sessionmaker(
        bind=migrated_test_engine, autoflush=False, expire_on_commit=False
    )
    demo_settings = Settings(app_env="demo", rag_provider="fake", agent_provider="fake")

    with SessionLocal() as session:
        # Start clean for the fictional demo hotel if present from prior tests
        reset_demo_environment(session, settings=demo_settings)
        second = seed_demo_dataset(session, settings=demo_settings)
        assert second == {
            "hotels_created": 0,
            "room_types_created": 0,
            "rooms_created": 0,
            "roles_created": 0,
            "inventory_created": 0,
            "menu_items_created": 0,
            "recipes_created": 0,
            "documents_created": 0,
            "reservations_created": 0,
        }

        hotel = session.scalar(
            select(Hotel).where(Hotel.slug == FICTIONAL_HOTEL["slug"])
        )
        assert hotel is not None

        room_count = session.scalar(
            select(func.count()).select_from(Room).where(Room.hotel_id == hotel.id)
        )
        assert room_count == 12

        roles = set(
            session.scalars(
                select(Membership.role).where(Membership.hotel_id == hotel.id)
            )
        )
        assert set(STAFF_ROLES).issubset(roles)
        assert len(DEMO_ROLE_USER_IDS) == len(STAFF_ROLES)

        assert (
            session.scalar(
                select(func.count())
                .select_from(MenuItem)
                .where(MenuItem.hotel_id == hotel.id)
            )
            >= 3
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(InventoryItem)
                .where(InventoryItem.hotel_id == hotel.id)
            )
            >= 3
        )
        assert (
            session.scalar(
                select(func.count())
                .select_from(Reservation)
                .where(Reservation.hotel_id == hotel.id)
            )
            >= 3
        )

        # Policy PDFs must be ingested and answerable via RAG
        ready_docs = session.scalar(
            select(func.count())
            .select_from(KnowledgeDocument)
            .where(
                KnowledgeDocument.hotel_id == hotel.id,
                KnowledgeDocument.status == "ready",
            )
        )
        assert ready_docs == 2

        rag_resp = query_hotel_knowledge(
            session,
            hotel_id=hotel.id,
            query="What time is breakfast served?",
            settings=demo_settings,
        )
        assert rag_resp.abstained is False
        assert rag_resp.citations
        assert "7:30 AM" in rag_resp.answer

        # Reset must strictly fail in production
        prod_settings = Settings(app_env="production", rag_provider="fake")
        with pytest.raises(RuntimeError, match="restricted"):
            reset_demo_environment(session, settings=prod_settings)

    # CLI reset must also fail fast without --confirm-demo or when APP_ENV=production
    proc_no_flag = subprocess.run(
        [sys.executable, str(_BACKEND_DIR / "scripts" / "demo_reset.py")],
        cwd=_BACKEND_DIR,
        capture_output=True,
        text=True,
    )
    assert proc_no_flag.returncode == 2

    proc_prod = subprocess.run(
        [
            sys.executable,
            str(_BACKEND_DIR / "scripts" / "demo_reset.py"),
            "--confirm-demo",
        ],
        cwd=_BACKEND_DIR,
        env={**os.environ, "APP_ENV": "production"},
        capture_output=True,
        text=True,
    )
    assert proc_prod.returncode == 2
