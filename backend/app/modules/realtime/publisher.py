"""Outbox publisher worker: publishes committed outbox events to Redis Pub/Sub."""

from __future__ import annotations

import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

import redis
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.connections import build_redis_client
from app.db import models as _all_models  # noqa: F401
from app.db.session import get_session_factory
from app.modules.realtime.models import OutboxEvent


def hotel_channel(hotel_id: uuid.UUID) -> str:
    return f"stayos:hotel:{hotel_id}"


def stay_channel(stay_id: uuid.UUID) -> str:
    return f"stayos:stay:{stay_id}"


def publish_outbox_record(redis_client: redis.Redis, row: OutboxEvent) -> None:
    message = json.dumps(row.payload)
    redis_client.publish(hotel_channel(row.hotel_id), message)
    if row.stay_id is not None:
        redis_client.publish(stay_channel(row.stay_id), message)


def publish_pending_outbox_events(
    session: Session,
    redis_client: redis.Redis,
    *,
    batch_size: int = 50,
) -> int:
    """Publish committed pending outbox rows to Redis using SKIP LOCKED."""
    now_utc = datetime.now(timezone.utc)
    rows = session.scalars(
        select(OutboxEvent)
        .where(
            OutboxEvent.processed_at.is_(None),
            OutboxEvent.next_attempt_at <= now_utc,
        )
        .order_by(OutboxEvent.created_at.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    ).all()

    published = 0
    for row in rows:
        try:
            publish_outbox_record(redis_client, row)
            row.processed_at = datetime.now(timezone.utc)
            row.last_error = None
            published += 1
        except Exception as exc:  # noqa: BLE001 - record failure and back off
            row.attempts += 1
            backoff_seconds = min(300, 2 ** min(row.attempts, 8))
            row.next_attempt_at = datetime.now(timezone.utc) + timedelta(
                seconds=backoff_seconds
            )
            row.last_error = type(exc).__name__

    session.commit()
    return published


def dispatch_inline_if_enabled(session: Session) -> None:
    """Optional single-process best-effort publish after commit when OUTBOX_INLINE_PUBLISH=true."""
    settings = get_settings()
    if not settings.outbox_inline_publish or not settings.normalized_redis_url:
        return
    client = build_redis_client(settings.normalized_redis_url)
    try:
        publish_pending_outbox_events(session, client)
    except Exception:  # noqa: BLE001 - outbox row stays committed for worker retry
        session.rollback()
    finally:
        client.close()


def main() -> int:
    settings = get_settings()
    if not settings.normalized_redis_url:
        raise RuntimeError("REDIS_URL is not configured for outbox publisher")

    redis_client = build_redis_client(settings.normalized_redis_url)
    session_factory = get_session_factory()
    print("StayOS outbox publisher running...")
    try:
        while True:
            with session_factory() as session:
                count = publish_pending_outbox_events(session, redis_client)
            if count == 0:
                time.sleep(1.0)
    except KeyboardInterrupt:
        return 0
    finally:
        redis_client.close()


if __name__ == "__main__":
    raise SystemExit(main())
