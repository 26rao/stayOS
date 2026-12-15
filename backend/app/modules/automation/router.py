from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.automation.qstash import execute_scheduled_job, verify_qstash_signature
from app.modules.automation.schemas import (
    FailedOutboxEventListResponse,
    NotificationChannelLiteral,
    NotificationListResponse,
)
from app.modules.automation.service import (
    list_failed_outbox_events,
    list_hotel_notifications,
)

router = APIRouter(tags=["automation"])


@router.post("/internal/qstash/{job_name}")
async def run_qstash_automation_job(
    job_name: str,
    request: Request,
    upstash_signature: str | None = Header(default=None, alias="Upstash-Signature"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Signed HTTP callback invoked by Upstash QStash schedules when AUTOMATION_SCHEDULER=qstash."""
    settings = get_settings()
    if settings.automation_scheduler != "qstash":
        raise AppError(
            409,
            "scheduler_mode_mismatch",
            "QStash callbacks are disabled while AUTOMATION_SCHEDULER is not set to 'qstash'",
        )
    raw_body = await request.body()
    verify_qstash_signature(
        upstash_signature,
        raw_body=raw_body,
        request_url=str(request.url),
        request_path=request.url.path,
        settings=settings,
    )
    processed = execute_scheduled_job(db, job_name=job_name, settings=settings)
    return {"status": "ok", "job": job_name, "processed": processed}


@router.get(
    "/hotels/{hotel_id}/notifications",
    response_model=NotificationListResponse,
)
def get_hotel_notifications(
    channel: NotificationChannelLiteral | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    return list_hotel_notifications(
        db,
        hotel_id=ctx.hotel_id,
        channel=channel,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/hotels/{hotel_id}/automation/failed-events",
    response_model=FailedOutboxEventListResponse,
)
def get_failed_outbox_events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> FailedOutboxEventListResponse:
    return list_failed_outbox_events(
        db,
        hotel_id=ctx.hotel_id,
        limit=limit,
        offset=offset,
    )
