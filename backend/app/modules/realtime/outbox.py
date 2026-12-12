from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.realtime.models import OutboxEvent


def enqueue_outbox_event(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    event_type: str,
    entity_id: uuid.UUID,
    stay_id: uuid.UUID | None = None,
    version: int | None = None,
) -> OutboxEvent:
    """Persist a non-sensitive outbox event in the same DB transaction as the mutation."""
    if version is None:
        prior = (
            session.scalar(
                select(func.count())
                .select_from(OutboxEvent)
                .where(
                    OutboxEvent.hotel_id == hotel_id,
                    OutboxEvent.entity_id == entity_id,
                )
            )
            or 0
        )
        version = int(prior) + 1

    event_id = uuid.uuid4()
    occurred_at = datetime.now(timezone.utc)
    payload = {
        "event_id": str(event_id),
        "type": event_type,
        "entity_id": str(entity_id),
        "version": version,
        "occurred_at": occurred_at.isoformat(),
    }
    row = OutboxEvent(
        id=event_id,
        hotel_id=hotel_id,
        stay_id=stay_id,
        event_type=event_type,
        entity_id=entity_id,
        version=version,
        payload=payload,
        next_attempt_at=occurred_at,
    )
    session.add(row)
    return row
