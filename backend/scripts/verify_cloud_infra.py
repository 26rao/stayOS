"""Verify Supabase PostgreSQL (pgvector + btree_gist) and Upstash Redis (TLS + Pub/Sub) compatibility."""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text

from app.core.config import get_settings
from app.core.connections import (
    REQUIRED_POSTGRES_EXTENSIONS,
    build_db_engine,
    build_redis_client,
)


def main() -> int:
    settings = get_settings()
    if not settings.normalized_database_url:
        print("FAIL: DATABASE_URL is missing in .env")
        return 1
    if not settings.normalized_redis_url:
        print("FAIL: REDIS_URL is missing in .env")
        return 1

    print("1. Checking Supabase PostgreSQL connectivity and extensions...")
    engine = build_db_engine(settings.normalized_database_url, pool_size=1, max_overflow=0)
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one()
            print(f"   PostgreSQL connected: {str(version).split(',')[0]}")

            rows = conn.execute(
                text(
                    "SELECT e.extname, n.nspname "
                    "FROM pg_extension e "
                    "JOIN pg_namespace n ON e.extnamespace = n.oid "
                    "WHERE e.extname IN ('vector', 'btree_gist') "
                    "ORDER BY e.extname"
                )
            ).all()
            found = {name: schema for name, schema in rows}
            print(f"   Extensions found: {found}")
            missing = [ext for ext in REQUIRED_POSTGRES_EXTENSIONS if ext not in found]
            if missing:
                print(f"FAIL: Missing PostgreSQL extensions: {missing}")
                return 1

            # Verify pgvector expression works in current search_path
            conn.execute(text("SELECT '[1,2,3]'::vector")).scalar_one()
            print("   pgvector cast check: OK")
    finally:
        engine.dispose()

    print("2. Checking Upstash Redis connectivity (TLS PING, SET/GET, Pub/Sub)...")
    client = build_redis_client(settings.normalized_redis_url)
    try:
        assert client.ping() is True
        probe_key = f"stayos:probe:{uuid.uuid4()}"
        client.set(probe_key, "ok", ex=30)
        assert client.get(probe_key) == "ok"
        client.delete(probe_key)

        channel = f"stayos:probe:pubsub:{uuid.uuid4()}"
        pubsub = client.pubsub()
        pubsub.subscribe(channel)
        client.publish(channel, "ping")
        received = None
        for _ in range(5):
            msg = pubsub.get_message(timeout=2.0)
            if msg and msg.get("type") == "message":
                received = msg.get("data")
                break
        pubsub.close()
        assert received == "ping", f"Expected pub/sub 'ping', got {received!r}"
        print("   Redis PING, SET/GET/DEL, and Pub/Sub check: OK")
    finally:
        client.close()

    print("ALL CLOUD INFRASTRUCTURE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
