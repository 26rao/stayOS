from __future__ import annotations

import json
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.analytics.schemas import (
    AuditLogListResponse,
    FeedbackLinkOut,
    FeedbackListResponse,
    FeedbackSubmitOut,
    OwnerAnalyticsOut,
    PublicFeedbackContextOut,
    PublicFeedbackSubmitRequest,
)
from app.modules.analytics.service import (
    get_owner_analytics,
    get_public_feedback_context,
    issue_stay_feedback_link,
    list_audit_logs,
    list_hotel_feedback,
    submit_public_feedback,
)
from app.modules.auth.dependencies import HotelContext, require_hotel_membership

router = APIRouter(tags=["analytics"])


@router.get("/hotels/{hotel_id}/analytics", response_model=OwnerAnalyticsOut)
def get_hotel_analytics(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> OwnerAnalyticsOut:
    effective_end = end_date or date.today()
    effective_start = start_date or (effective_end - timedelta(days=6))
    return get_owner_analytics(
        db,
        hotel_id=ctx.hotel_id,
        start_date=effective_start,
        end_date=effective_end,
    )


@router.get("/hotels/{hotel_id}/audit-logs", response_model=AuditLogListResponse)
def get_hotel_audit_logs(
    entity_type: str | None = Query(default=None, max_length=64),
    action: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    return list_audit_logs(
        db,
        hotel_id=ctx.hotel_id,
        entity_type=entity_type,
        action=action,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hotels/{hotel_id}/stays/{stay_id}/feedback-link",
    response_model=FeedbackLinkOut,
)
def post_stay_feedback_link(
    stay_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> FeedbackLinkOut:
    return issue_stay_feedback_link(
        db, hotel_id=ctx.hotel_id, stay_id=stay_id
    )


@router.get("/hotels/{hotel_id}/feedback", response_model=FeedbackListResponse)
def get_hotel_feedback_list(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> FeedbackListResponse:
    return list_hotel_feedback(
        db, hotel_id=ctx.hotel_id, limit=limit, offset=offset
    )


@router.get("/public/feedback", response_model=PublicFeedbackContextOut)
def get_public_feedback(
    token: str = Query(min_length=8, max_length=256),
    db: Session = Depends(get_db),
) -> PublicFeedbackContextOut:
    return get_public_feedback_context(db, raw_token=token)


@router.post(
    "/public/feedback",
    response_model=FeedbackSubmitOut,
    status_code=status.HTTP_201_CREATED,
)
def post_public_feedback(
    payload: PublicFeedbackSubmitRequest,
    db: Session = Depends(get_db),
) -> FeedbackSubmitOut:
    return submit_public_feedback(
        db,
        raw_token=payload.token,
        rating=payload.rating,
        comment=payload.comment,
    )


@router.get("/hotels/{hotel_id}/evaluation-report")
def get_hotel_evaluation_report(
    _ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
) -> dict[str, Any]:
    report_path = (
        Path(__file__).resolve().parents[4]
        / "evaluations"
        / "reports"
        / "latest_report.json"
    )
    if not report_path.is_file():
        return {"available": False}
    data = json.loads(report_path.read_text(encoding="utf-8"))
    return {"available": True, **data}
