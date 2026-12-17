"""Upstash QStash signed callback verification and scheduled automation dispatch."""

from __future__ import annotations

import base64
import hashlib
import hmac
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import jwt
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.connections import build_redis_client
from app.core.errors import AppError
from app.modules.automation.service import (
    handle_outbox_automation,
    run_arrival_reminders,
    run_low_stock_alerts,
    run_task_overdue_escalations,
)
from app.modules.realtime.publisher import publish_pending_outbox_events

# 4 schedules totaling 149 messages/day — well inside Upstash QStash free tier.
QSTASH_SCHEDULES: dict[str, dict[str, str]] = {
    "outbox": {
        "cron": "*/30 * * * *",
        "description": "Catch-up outbox sweep alongside inline publishing (48/day)",
    },
    "overdue-tasks": {
        "cron": "*/15 * * * *",
        "description": "Escalate overdue housekeeping and maintenance tasks (96/day)",
    },
    "low-stock": {
        "cron": "0 */6 * * *",
        "description": "Emit low-stock inventory alerts (4/day)",
    },
    "arrival-reminders": {
        "cron": "0 8 * * *",
        "description": "Dispatch upcoming reservation arrival reminders (1/day)",
    },
}


def verify_qstash_signature(
    signature: str | None,
    *,
    raw_body: bytes,
    request_url: str,
    request_path: str,
    settings: Settings,
) -> dict[str, Any]:
    """Verify QStash Upstash-Signature JWT (current or rotated next key) and SHA-256 body hash."""
    keys = [
        k.strip()
        for k in (settings.qstash_current_signing_key, settings.qstash_next_signing_key)
        if k and k.strip()
    ]
    if not keys:
        raise AppError(
            503,
            "qstash_unconfigured",
            "QStash signing keys are not configured",
        )
    if not signature or not signature.strip():
        raise AppError(401, "invalid_qstash_signature", "Missing Upstash-Signature header")

    token = signature.strip()
    claims: dict[str, Any] | None = None
    for key in keys:
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=["HS256"],
                issuer="Upstash",
                options={"require": ["exp", "iss", "sub"]},
            )
            break
        except InvalidTokenError:
            continue

    if claims is None:
        raise AppError(
            401,
            "invalid_qstash_signature",
            "Invalid or expired QStash signature",
        )

    sub = str(claims.get("sub") or "")
    configured_base = settings.backend_public_url.strip().rstrip("/")
    if configured_base:
        expected_sub = f"{configured_base}{request_path}"
        sub_valid = hmac.compare_digest(sub, expected_sub)
    else:
        parsed_sub = urlsplit(sub)
        parsed_req = urlsplit(request_url)
        sub_valid = (
            parsed_sub.path == request_path and parsed_sub.netloc == parsed_req.netloc
        )
    if not sub_valid:
        raise AppError(
            401,
            "invalid_qstash_signature",
            "QStash signature destination mismatch",
        )

    body_claim = claims.get("body")
    expected_digest = (
        base64.urlsafe_b64encode(hashlib.sha256(raw_body).digest())
        .decode("ascii")
        .rstrip("=")
    )
    if not isinstance(body_claim, str) or not hmac.compare_digest(
        body_claim.removesuffix("="), expected_digest
    ):
        raise AppError(
            401,
            "invalid_qstash_signature",
            "QStash signature body digest mismatch",
        )

    return claims


def execute_scheduled_job(
    session: Session,
    *,
    job_name: str,
    settings: Settings,
    redis_client: Any = None,
    now_utc: datetime | None = None,
) -> int:
    """Run one named scheduled automation job reusing transactional automation services."""
    if job_name not in QSTASH_SCHEDULES:
        raise AppError(
            404,
            "unknown_automation_job",
            f"Unknown automation job: {job_name}",
        )

    if job_name == "outbox":
        own_client = False
        client = redis_client
        if client is None:
            redis_url = settings.normalized_redis_url
            if not redis_url:
                raise AppError(
                    503,
                    "redis_unconfigured",
                    "REDIS_URL is required to run the outbox sweep",
                )
            client = build_redis_client(redis_url)
            own_client = True
        try:
            return publish_pending_outbox_events(
                session,
                client,
                on_event=handle_outbox_automation,
                now_utc=now_utc,
            )
        finally:
            if own_client:
                client.close()

    if job_name == "overdue-tasks":
        return run_task_overdue_escalations(session, now_utc=now_utc)
    if job_name == "low-stock":
        return run_low_stock_alerts(session, now_utc=now_utc)
    return run_arrival_reminders(session, now_utc=now_utc)
