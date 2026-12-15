from __future__ import annotations

from datetime import datetime, timezone

from app.core.config import get_settings
from app.core.connections import build_redis_client
from app.db.session import get_session_factory
from app.modules.automation.qstash import execute_scheduled_job
from app.workflows.celery_app import celery_app


def _ensure_celery_scheduler_enabled():
    settings = get_settings()
    if settings.automation_scheduler != "celery":
        raise RuntimeError(
            "Celery scheduler tasks are disabled while AUTOMATION_SCHEDULER != 'celery'"
        )
    return settings


def _run_timed_celery_job(job_name: str, now_iso: str | None) -> int:
    settings = _ensure_celery_scheduler_enabled()
    now_utc = (
        datetime.fromisoformat(now_iso) if now_iso else datetime.now(timezone.utc)
    )
    with get_session_factory()() as session:
        return execute_scheduled_job(
            session,
            job_name=job_name,
            settings=settings,
            now_utc=now_utc,
        )


@celery_app.task(name="stayos.process_outbox")
def process_outbox_task() -> int:
    settings = _ensure_celery_scheduler_enabled()
    if not settings.normalized_redis_url:
        return 0
    redis_client = build_redis_client(settings.normalized_redis_url)
    try:
        with get_session_factory()() as session:
            return execute_scheduled_job(
                session,
                job_name="outbox",
                settings=settings,
                redis_client=redis_client,
            )
    finally:
        redis_client.close()


@celery_app.task(name="stayos.escalate_overdue_tasks")
def escalate_overdue_tasks_task(now_iso: str | None = None) -> int:
    return _run_timed_celery_job("overdue-tasks", now_iso)


@celery_app.task(name="stayos.check_low_stock_alerts")
def check_low_stock_alerts_task(now_iso: str | None = None) -> int:
    return _run_timed_celery_job("low-stock", now_iso)


@celery_app.task(name="stayos.send_arrival_reminders")
def send_arrival_reminders_task(now_iso: str | None = None) -> int:
    return _run_timed_celery_job("arrival-reminders", now_iso)
