from __future__ import annotations

import ssl

from celery import Celery

from app.core.config import get_settings


def create_celery_app() -> Celery:
    settings = get_settings()
    redis_url = settings.normalized_redis_url or "memory://"
    app = Celery(
        "stayos",
        broker=redis_url,
        backend=redis_url if redis_url.startswith("redis") else "cache+memory://",
        include=["app.workflows.tasks"],
    )
    conf: dict[str, object] = {
        "task_serializer": "json",
        "accept_content": ["json"],
        "result_serializer": "json",
        "timezone": "UTC",
        "enable_utc": True,
        "beat_schedule": {
            "outbox-polling": {
                "task": "stayos.process_outbox",
                "schedule": 5.0,
            },
            "task-overdue-escalation": {
                "task": "stayos.escalate_overdue_tasks",
                "schedule": 60.0,
            },
            "low-stock-alerts": {
                "task": "stayos.check_low_stock_alerts",
                "schedule": 300.0,
            },
            "arrival-reminders": {
                "task": "stayos.send_arrival_reminders",
                "schedule": 3600.0,
            },
        },
    }
    if settings.automation_scheduler != "celery":
        conf["beat_schedule"] = {}
    if redis_url.startswith("rediss://"):
        ssl_opts = {"ssl_cert_reqs": ssl.CERT_REQUIRED}
        conf["broker_use_ssl"] = ssl_opts
        conf["redis_backend_use_ssl"] = ssl_opts

    app.conf.update(conf)
    return app


celery_app = create_celery_app()
