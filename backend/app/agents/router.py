from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.agents.schemas import (
    AgentRunListResponse,
    AssistantMessageRequest,
    AssistantMessageResponse,
)
from app.agents.service import (
    handle_guest_assistant_message,
    handle_public_booking_assistant_message,
    list_hotel_agent_runs,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.stays.dependencies import get_current_guest
from app.modules.stays.schemas import GuestMeOut

router = APIRouter(tags=["assistant"])


@router.post("/guest/assistant/messages", response_model=AssistantMessageResponse)
def post_guest_assistant_message(
    payload: AssistantMessageRequest,
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> AssistantMessageResponse:
    return handle_guest_assistant_message(
        db,
        hotel_id=guest.hotel_id,
        stay_id=guest.stay_id,
        payload=payload,
        settings=get_settings(),
    )


@router.post(
    "/public/{slug}/assistant/messages",
    response_model=AssistantMessageResponse,
)
def post_public_booking_assistant_message(
    slug: str,
    payload: AssistantMessageRequest,
    db: Session = Depends(get_db),
) -> AssistantMessageResponse:
    return handle_public_booking_assistant_message(
        db, slug=slug, payload=payload, settings=get_settings()
    )


@router.get("/hotels/{hotel_id}/agent-runs", response_model=AgentRunListResponse)
def get_hotel_agent_runs(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> AgentRunListResponse:
    return list_hotel_agent_runs(
        db, hotel_id=ctx.hotel_id, limit=limit, offset=offset
    )
