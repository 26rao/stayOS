from __future__ import annotations

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from app.core.config import get_settings
from app.core.connections import build_db_engine


@pytest.fixture(scope="session")
def migrated_test_engine():
    from app.db.premium_demo_seed import database_identity

    settings = get_settings()
    test_url = settings.normalized_test_database_url
    if not test_url:
        pytest.skip("TEST_DATABASE_URL is not configured")
    if settings.normalized_database_url and database_identity(test_url) == database_identity(settings.normalized_database_url):
        pytest.fail("TEST_DATABASE_URL must be distinct from DATABASE_URL")

    drop_engine = build_db_engine(test_url, pool_size=1, max_overflow=0)
    try:
        with drop_engine.begin() as conn:
            conn.execute(
                text(
                    "DROP TABLE IF EXISTS agent_actions, agent_runs, document_chunks, knowledge_documents, feedbacks, feedback_tokens, audit_logs, payments, invoice_lines, invoices, notifications, outbox_events, staff_tasks, service_requests, order_items, orders, recipes, inventory_movements, inventory_items, menu_items, guest_sessions, stays, reservations, booking_groups, guests, memberships, rooms, room_types, hotels, alembic_version CASCADE"
                )
            )
    finally:
        drop_engine.dispose()

    cfg = Config("alembic.ini")
    cfg.attributes["database_url"] = test_url
    command.upgrade(cfg, "head")

    engine = build_db_engine(test_url, pool_size=4, max_overflow=4)
    try:
        yield engine
    finally:
        engine.dispose()
