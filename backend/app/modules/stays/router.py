from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import CSRF_COOKIE_NAME
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.stays.dependencies import (
    GUEST_SESSION_COOKIE_NAME,
    get_current_guest,
)
from app.modules.stays.schemas import (
    GuestCredentialIssueOut,
    GuestCredentialIssueRequest,
    GuestMeOut,
    GuestSessionExchangeOut,
    GuestSessionExchangeRequest,
    PublicRoomAccessInfoOut,
    RoomQrOut,
    StayOut,
)
from app.modules.stays.service import (
    check_in_reservation,
    exchange_guest_credential,
    generate_room_qr,
    get_public_room_access_info,
    issue_guest_session_credential,
)

router = APIRouter(tags=["stays"])


@router.post(
    "/hotels/{hotel_id}/reservations/{reservation_id}/check-in",
    response_model=StayOut,
    status_code=status.HTTP_201_CREATED,
)
def post_check_in(
    reservation_id: uuid.UUID,
    ctx: HotelContext = Depends(require_hotel_membership(("owner", "reception"))),
    db: Session = Depends(get_db),
) -> StayOut:
    return check_in_reservation(
        db,
        hotel_id=ctx.hotel_id,
        reservation_id=reservation_id,
    )


@router.post(
    "/hotels/{hotel_id}/stays/{stay_id}/guest-session",
    response_model=GuestCredentialIssueOut,
    status_code=status.HTTP_201_CREATED,
)
def post_issue_guest_session(
    stay_id: uuid.UUID,
    payload: GuestCredentialIssueRequest | None = None,
    ctx: HotelContext = Depends(require_hotel_membership(("owner", "reception"))),
    db: Session = Depends(get_db),
) -> GuestCredentialIssueOut:
    settings = get_settings()
    ttl = payload.ttl_minutes if payload is not None else 60
    return issue_guest_session_credential(
        db,
        hotel_id=ctx.hotel_id,
        stay_id=stay_id,
        frontend_base_url=settings.frontend_base_url,
        ttl_minutes=ttl,
    )


@router.get(
    "/hotels/{hotel_id}/rooms/{room_id}/qr",
    response_model=RoomQrOut,
)
def get_room_qr(
    room_id: uuid.UUID,
    ctx: HotelContext = Depends(require_hotel_membership(("owner", "reception"))),
    db: Session = Depends(get_db),
) -> RoomQrOut:
    settings = get_settings()
    return generate_room_qr(
        db,
        hotel_id=ctx.hotel_id,
        room_id=room_id,
        frontend_base_url=settings.frontend_base_url,
    )


@router.get(
    "/public/{slug}/rooms/{room_number}/access-info",
    response_model=PublicRoomAccessInfoOut,
)
def get_room_access_info(
    slug: str,
    room_number: str,
    db: Session = Depends(get_db),
) -> PublicRoomAccessInfoOut:
    return get_public_room_access_info(db, slug=slug, room_number=room_number)


@router.post(
    "/guest/session/exchange",
    response_model=GuestSessionExchangeOut,
)
def post_exchange_guest_session(
    payload: GuestSessionExchangeRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> GuestSessionExchangeOut:
    out, session_token = exchange_guest_credential(
        db,
        credential=payload.credential,
        hotel_slug=payload.hotel_slug,
        room_number=payload.room_number,
    )
    settings = get_settings()
    csrf_token = secrets.token_urlsafe(24)
    is_prod = settings.app_env == "production"
    response.set_cookie(
        key=GUEST_SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        expires=out.expires_at,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite="lax",
        secure=is_prod,
        expires=out.expires_at,
        path="/",
    )
    out.csrf_token = csrf_token
    return out


@router.get("/guest/me", response_model=GuestMeOut)
def get_guest_me(
    guest: GuestMeOut = Depends(get_current_guest),
) -> GuestMeOut:
    return guest
