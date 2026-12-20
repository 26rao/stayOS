from __future__ import annotations

import hashlib
import io
import secrets
import uuid
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo

import qrcode
import qrcode.image.svg
from sqlalchemy import select, update
from sqlalchemy.sql import SQLColumnExpression
from sqlalchemy.sql.selectable import Exists
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.hotels.models import Hotel, Room
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import GuestSession, Stay
from app.modules.stays.schemas import (
    CheckInEligibility,
    GuestCredentialIssueOut,
    GuestMeOut,
    GuestSessionExchangeOut,
    PublicRoomAccessInfoOut,
    RoomQrOut,
    StayOut,
)


def hash_guest_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _hotel_today(tz_name: str) -> date:
    return datetime.now(ZoneInfo(tz_name)).date()


def assess_check_in(
    reservation: Reservation, room: Room, today: date, *, occupied: bool
) -> CheckInEligibility:
    if reservation.status == "checked_in":
        return CheckInEligibility.CHECKED_IN
    if reservation.status != "confirmed":
        return CheckInEligibility.CLOSED
    if today < reservation.arrival_date:
        return CheckInEligibility.NOT_YET
    if today >= reservation.departure_date:
        return CheckInEligibility.ENDED
    if occupied:
        return CheckInEligibility.OCCUPIED
    if room.operational_status == "dirty":
        return CheckInEligibility.DIRTY
    if room.operational_status == "out_of_service":
        return CheckInEligibility.MAINTENANCE
    return CheckInEligibility.READY


def occupied_room(
    room_id: SQLColumnExpression[uuid.UUID] | uuid.UUID,
    hotel_id: SQLColumnExpression[uuid.UUID] | uuid.UUID,
) -> Exists:
    return select(Stay.id).where(
        Stay.hotel_id == hotel_id,
        Stay.room_id == room_id,
        Stay.checked_out_at.is_(None),
    ).correlate_except(Stay).exists()


def _stay_expiry_utc(departure_date: date, tz_name: str, now_utc: datetime) -> datetime:
    end_local = datetime.combine(
        departure_date, time(23, 59, 59), tzinfo=ZoneInfo(tz_name)
    )
    end_utc = end_local.astimezone(timezone.utc)
    return max(end_utc, now_utc + timedelta(hours=1))


def check_in_reservation(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    reservation_id: uuid.UUID,
) -> StayOut:
    row = session.execute(
        select(Reservation, Guest, Room, Hotel)
        .join(
            Guest,
            (Guest.id == Reservation.guest_id)
            & (Guest.hotel_id == Reservation.hotel_id),
        )
        .join(
            Room,
            (Room.id == Reservation.room_id)
            & (Room.hotel_id == Reservation.hotel_id),
        )
        .join(Hotel, Hotel.id == Reservation.hotel_id)
        .where(
            Reservation.id == reservation_id,
            Reservation.hotel_id == hotel_id,
        )
        .with_for_update(of=(Reservation, Room))
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Reservation not found")

    reservation, guest, room, hotel = row
    today_local = _hotel_today(hotel.timezone)
    # Read occupancy after the room lock so same-day check-ins serialize.
    occupied = bool(session.scalar(select(occupied_room(room.id, hotel_id))))
    eligibility = assess_check_in(reservation, room, today_local, occupied=occupied)
    if eligibility in (CheckInEligibility.CHECKED_IN, CheckInEligibility.CLOSED):
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot check in reservation in '{reservation.status}' status",
        )
    if eligibility == CheckInEligibility.OCCUPIED:
        raise AppError(
            409, "room_occupied", f"Check out the current guest in room {room.number} before checking in this reservation"
        )
    if eligibility in (CheckInEligibility.DIRTY, CheckInEligibility.MAINTENANCE):
        raise AppError(
            409,
            "room_not_ready",
            f"Room {room.number} is '{room.operational_status}' and must be 'ready' for check-in",
        )

    if eligibility in (CheckInEligibility.NOT_YET, CheckInEligibility.ENDED):
        raise AppError(
            409,
            "invalid_check_in_date",
            f"Check-in date ({today_local.isoformat()}) is outside reservation window "
            f"[{reservation.arrival_date.isoformat()}, {reservation.departure_date.isoformat()})",
        )

    now_utc = datetime.now(timezone.utc)
    reservation.status = "checked_in"
    stay = Stay(
        hotel_id=hotel_id,
        reservation_id=reservation.id,
        room_id=room.id,
        checked_in_at=now_utc,
    )
    session.add(stay)
    session.flush()
    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="reservation.checked_in",
        entity_id=reservation.id,
        stay_id=stay.id,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(stay)

    return StayOut(
        id=stay.id,
        hotel_id=stay.hotel_id,
        reservation_id=stay.reservation_id,
        room_id=stay.room_id,
        room_number=room.number,
        guest_name=guest.name,
        arrival_date=reservation.arrival_date,
        departure_date=reservation.departure_date,
        booking_reference=reservation.booking_reference,
        checked_in_at=stay.checked_in_at,
        checked_out_at=stay.checked_out_at,
    )


def issue_guest_session_credential(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    frontend_base_url: str,
    ttl_minutes: int = 60,
) -> GuestCredentialIssueOut:
    row = session.execute(
        select(Stay, Room, Hotel)
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
        .join(Hotel, Hotel.id == Stay.hotel_id)
        .where(Stay.id == stay_id, Stay.hotel_id == hotel_id)
        .with_for_update(of=Stay)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Stay not found")

    stay, room, hotel = row
    if stay.checked_out_at is not None:
        raise AppError(
            409, "stay_checked_out", "Cannot issue guest session after checkout"
        )

    now = datetime.now(timezone.utc)
    # Replace unused codes while keeping already-exchanged guest sessions alive.
    session.execute(
        update(GuestSession)
        .where(
            GuestSession.hotel_id == hotel_id,
            GuestSession.stay_id == stay_id,
            GuestSession.exchange_code_hash.is_not(None),
            GuestSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    credential = secrets.token_urlsafe(24)
    expires_at = now + timedelta(minutes=ttl_minutes)
    guest_session = GuestSession(
        hotel_id=hotel_id,
        stay_id=stay.id,
        exchange_code_hash=hash_guest_token(credential),
        token_hash=None,
        expires_at=expires_at,
    )
    session.add(guest_session)
    session.commit()
    session.refresh(guest_session)

    access_url = (
        f"{frontend_base_url}/guest/access"
        f"?hotel={quote(hotel.slug)}&room={quote(room.number)}"
    )
    return GuestCredentialIssueOut(
        guest_session_id=guest_session.id,
        stay_id=stay.id,
        room_number=room.number,
        credential=credential,
        expires_at=guest_session.expires_at,
        access_url=access_url,
    )


class GuestCredentialRejected(AppError):
    def __init__(self, reason: str, message: str) -> None:
        super().__init__(401, "unauthenticated", message)
        self.reason = reason


def exchange_guest_credential(
    session: Session,
    *,
    credential: str,
    hotel_slug: str | None = None,
    room_number: str | None = None,
) -> tuple[GuestSessionExchangeOut, str]:
    raw_cred = credential.strip()
    if not raw_cred:
        raise GuestCredentialRejected("empty", "Guest credential is required")

    row = session.execute(
        select(GuestSession, Stay, Reservation, Room, Hotel)
        .join(
            Stay,
            (Stay.id == GuestSession.stay_id)
            & (Stay.hotel_id == GuestSession.hotel_id),
        )
        .join(
            Reservation,
            (Reservation.id == Stay.reservation_id)
            & (Reservation.hotel_id == Stay.hotel_id),
        )
        .join(
            Room,
            (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id),
        )
        .join(Hotel, Hotel.id == Stay.hotel_id)
        .where(GuestSession.exchange_code_hash == hash_guest_token(raw_cred))
        .with_for_update(of=GuestSession)
    ).first()

    if row is None:
        raise GuestCredentialRejected("no_unused_match", "Invalid or already used guest credential")

    guest_session, stay, reservation, room, hotel = row
    now_utc = datetime.now(timezone.utc)
    reason = (
        "checked_out" if stay.checked_out_at is not None
        else "revoked" if guest_session.revoked_at is not None
        else "expired" if guest_session.expires_at <= now_utc else None
    )
    if reason:
        raise GuestCredentialRejected(reason, "Guest credential has expired or been revoked")

    if hotel_slug and hotel.slug != hotel_slug.strip():
        raise GuestCredentialRejected("hotel_mismatch", "Credential does not match this hotel")
    if room_number and room.number != room_number.strip():
        raise GuestCredentialRejected("room_mismatch", "Credential does not match this room")

    session_token = secrets.token_urlsafe(32)
    guest_session.token_hash = hash_guest_token(session_token)
    guest_session.exchange_code_hash = None
    guest_session.exchanged_at = now_utc
    guest_session.expires_at = _stay_expiry_utc(
        reservation.departure_date, hotel.timezone, now_utc
    )

    out = GuestSessionExchangeOut(
        session_token=session_token,
        expires_at=guest_session.expires_at,
        stay_id=stay.id,
        hotel_id=hotel.id,
        hotel_name=hotel.name,
        room_number=room.number,
    )
    return out, session_token


def resolve_active_guest_session(session: Session, raw_token: str) -> GuestMeOut:
    token = raw_token.strip()
    if not token:
        raise AppError(401, "unauthenticated", "Guest session token required")
    return resolve_active_guest_session_by_hash(session, hash_guest_token(token))


def resolve_active_guest_session_by_hash(session: Session, token_hash: str) -> GuestMeOut:

    row = session.execute(
        select(GuestSession, Stay, Reservation, Guest, Room, Hotel)
        .join(
            Stay,
            (Stay.id == GuestSession.stay_id)
            & (Stay.hotel_id == GuestSession.hotel_id),
        )
        .join(
            Reservation,
            (Reservation.id == Stay.reservation_id)
            & (Reservation.hotel_id == Stay.hotel_id),
        )
        .join(
            Guest,
            (Guest.id == Reservation.guest_id)
            & (Guest.hotel_id == Reservation.hotel_id),
        )
        .join(
            Room,
            (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id),
        )
        .join(Hotel, Hotel.id == Stay.hotel_id)
        .where(GuestSession.token_hash == token_hash)
    ).first()

    if row is None:
        raise AppError(401, "unauthenticated", "Invalid guest session")

    guest_session, stay, reservation, guest, room, hotel = row
    now_utc = datetime.now(timezone.utc)
    if (
        guest_session.revoked_at is not None
        or guest_session.expires_at <= now_utc
        or stay.checked_out_at is not None
    ):
        raise AppError(401, "unauthenticated", "Guest session expired or revoked")

    return GuestMeOut(
        stay_id=stay.id,
        hotel_id=hotel.id,
        hotel_name=hotel.name,
        hotel_slug=hotel.slug,
        room_id=room.id,
        room_number=room.number,
        guest_name=guest.name,
        arrival_date=reservation.arrival_date,
        departure_date=reservation.departure_date,
        booking_reference=reservation.booking_reference,
        checked_in_at=stay.checked_in_at,
        expires_at=guest_session.expires_at,
    )


def generate_room_qr(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    room_id: uuid.UUID,
    frontend_base_url: str,
) -> RoomQrOut:
    row = session.execute(
        select(Room, Hotel)
        .join(Hotel, Hotel.id == Room.hotel_id)
        .where(Room.id == room_id, Room.hotel_id == hotel_id)
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Room not found")

    room, hotel = row
    access_url = (
        f"{frontend_base_url}/guest/access"
        f"?hotel={quote(hotel.slug)}&room={quote(room.number)}"
    )
    img = qrcode.make(access_url, image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    return RoomQrOut(
        hotel_id=hotel.id,
        room_id=room.id,
        room_number=room.number,
        access_url=access_url,
        svg=buf.getvalue().decode("utf-8"),
    )


def get_public_room_access_info(
    session: Session, *, slug: str, room_number: str
) -> PublicRoomAccessInfoOut:
    row = session.execute(
        select(Room, Hotel)
        .join(Hotel, Hotel.id == Room.hotel_id)
        .where(
            Hotel.slug == slug,
            Hotel.active.is_(True),
            Room.number == room_number,
        )
    ).first()
    if row is None:
        raise AppError(404, "not_found", "Room not found")

    room, hotel = row
    return PublicRoomAccessInfoOut(
        hotel_name=hotel.name,
        hotel_slug=hotel.slug,
        room_number=room.number,
    )
