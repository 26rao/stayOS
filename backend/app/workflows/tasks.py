from __future__ import annotations

from datetime import datetime, timezone

from app.core.config import get_settings
from app.core.connections import build_redis_client
from app.db.session import get_session_factory
from app.modules.automation.service import (
    handle_outbox_automation,
    run_arrival_reminders,
    run_low_stock_alerts,
    run_task_overdue_escalations,
)
from app.modules.realtime.publisher import publish_pending_outbox_events
from app.workflows.celery_app import celery_app


@celery_app.task(name="stayos.process_outbox")
def process_outbox_task() -> int:
    settings = get_settings()
    if not settings.normalized_redis_url:
        return 0
    redis_client = build_redis_client(settings.normalized_redis_url)
    session_factory = get_session_factory()
    try:
        with session_factory() as session:
            return publish_pending_outbox_events(
                session,
                redis_client,
                on_event=handle_outbox_automation,
            )
    finally:
        redis_client.close()


@celery_app.task(name="stayos.escalate_overdue_tasks")
def escalate_overdue_tasks_task(now_iso: str | None = None) -> int:
    now_utc = (
        datetime.fromisoformat(now_iso) if now_iso else datetime.now(timezone.utc)
    )
    with get_session_factory()() as session:
        return run_task_overdue_escalations(session, now_utc=now_utc)


@celery_app.task(name="stayos.check_low_stock_alerts")
def check_low_stock_alerts_task(now_iso: str | None = None) -> int:
    now_utc = (
        datetime.fromisoformat(now_iso) if now_iso else datetime.now(timezone.utc)
    )
    with get_session_factory()() as session:
        return run_low_stock_alerts(session, now_utc=now_utc)


@celery_app.task(name="stayos.send_arrival_reminders")
def send_arrival_reminders_task(now_iso: str | None = None) -> int:
    now_utc = (
        datetime.fromisoformat(now_iso) if now_iso else datetime.now(timezone.utc)
    )
    with get_session_factory()() as session:
        return run_arrival_reminders(session, now_utc=now_utc)
