from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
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


@router.get(
    "/hotels/{hotel_id}/notifications",
    response_model=NotificationListResponse,
)
def get_hotel_notifications(
    channel: NotificationChannelLiteral | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner", "reception"))),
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
