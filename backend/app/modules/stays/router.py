from __future__ import annotations

import logging
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import get_request_id
from app.core.security import CSRF_COOKIE_NAME
from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.stays.dependencies import (
    GUEST_SESSION_COOKIE_NAME,
    get_current_guest,
    get_guest_session_token,
)
from app.modules.stays.models import GuestSession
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
    GuestCredentialRejected,
    check_in_reservation,
    exchange_guest_credential,
    generate_room_qr,
    get_public_room_access_info,
    hash_guest_token,
    issue_guest_session_credential,
)

router = APIRouter(tags=["stays"])
logger = logging.getLogger("stayos.guest_access")


@router.post(
    "/hotels/{hotel_id}/reservations/{reservation_id}/check-in",
    response_model=StayOut,
    status_code=status.HTTP_201_CREATED,
)
def post_check_in(
    reservation_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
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
    request: Request,
    payload: GuestCredentialIssueRequest | None = None,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> GuestCredentialIssueOut:
    settings = get_settings()
    ttl = payload.ttl_minutes if payload is not None else 60
    issued = issue_guest_session_credential(
        db,
        hotel_id=ctx.hotel_id,
        stay_id=stay_id,
        frontend_base_url=settings.frontend_base_url,
        ttl_minutes=ttl,
    )
    logger.info("Guest access code issued", extra={"request_id": get_request_id(request)})
    return issued


@router.get(
    "/hotels/{hotel_id}/rooms/{room_id}/qr",
    response_model=RoomQrOut,
)
def get_room_qr(
    room_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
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


def _utc_cookie_expires(expires_at: datetime) -> datetime:
    """Normalize DB-returned datetimes (e.g. ZoneInfo('Etc/UTC')) to timezone.utc for Starlette set_cookie."""
    if expires_at.tzinfo is None:
        return expires_at.replace(tzinfo=timezone.utc)
    return expires_at.astimezone(timezone.utc)


@router.post(
    "/guest/session/exchange",
    response_model=GuestSessionExchangeOut,
)
def post_exchange_guest_session(
    payload: GuestSessionExchangeRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> GuestSessionExchangeOut:
    request_id = get_request_id(request)
    try:
        out, session_token = exchange_guest_credential(
            db, credential=payload.credential, hotel_slug=payload.hotel_slug, room_number=payload.room_number,
        )
    except GuestCredentialRejected as exc:
        logger.info("Guest access exchange rejected (%s)", exc.reason, extra={"request_id": request_id})
        raise
    settings = get_settings()
    csrf_token = secrets.token_urlsafe(24)
    cookie_secure = settings.effective_cookie_secure
    cookie_samesite = settings.effective_cookie_samesite
    cookie_expires = _utc_cookie_expires(out.expires_at)
    response.set_cookie(
        key=GUEST_SESSION_COOKIE_NAME,
        value=session_token,
        httponly=True,
        samesite=cookie_samesite,
        secure=cookie_secure,
        expires=cookie_expires,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        httponly=False,
        samesite=cookie_samesite,
        secure=cookie_secure,
        expires=cookie_expires,
        path="/",
    )
    out.csrf_token = csrf_token
    # A cookie or response preparation failure must roll back code consumption.
    db.commit()
    logger.info("Guest access exchange committed with session cookies", extra={"request_id": request_id})
    return out


@router.get("/guest/me", response_model=GuestMeOut)
def get_guest_me(
    guest: GuestMeOut = Depends(get_current_guest),
) -> GuestMeOut:
    return guest


@router.delete("/guest/session", status_code=status.HTTP_204_NO_CONTENT)
def delete_guest_session(
    response: Response,
    raw_token: str = Depends(get_guest_session_token),
    db: Session = Depends(get_db),
) -> None:
    db.execute(
        update(GuestSession)
        .where(
            GuestSession.token_hash == hash_guest_token(raw_token.strip()),
            GuestSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(timezone.utc))
    )
    db.commit()
    response.delete_cookie(GUEST_SESSION_COOKIE_NAME, httponly=True)
    response.delete_cookie(CSRF_COOKIE_NAME)
