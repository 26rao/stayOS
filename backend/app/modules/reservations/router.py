from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.reservations.booking_options import get_booking_options
from app.modules.reservations.groups import create_group_reservation
from app.modules.reservations.schemas import (
    BookingOptions,
    GroupReservationCreate,
    GroupReservationOut,
    PublicAvailabilityResponse,
    PublicReservationCreate,
    ReservationListResponse,
    ReservationOut,
    ReservationStatusLiteral,
)
from app.modules.reservations.service import (
    cancel_hotel_reservation,
    create_public_reservation,
    get_public_availability,
    list_hotel_reservations,
)

router = APIRouter(tags=["reservations"])


@router.get("/public/{slug}/booking-options", response_model=BookingOptions)
def get_public_booking_options(
    slug: str, arrival: date, departure: date,
    guests: int = Query(default=1, ge=1, le=20), db: Session = Depends(get_db),
) -> BookingOptions:
    return get_booking_options(db, slug=slug, arrival=arrival, departure=departure, guests=guests)


@router.post("/public/{slug}/booking-groups", response_model=GroupReservationOut, status_code=status.HTTP_201_CREATED)
def post_booking_group(
    slug: str, payload: GroupReservationCreate,
    idempotency_key: str = Header(alias="Idempotency-Key", min_length=1, max_length=128),
    db: Session = Depends(get_db),
) -> JSONResponse:
    confirmation, replayed = create_group_reservation(db, slug=slug, payload=payload, idempotency_key=idempotency_key)
    return JSONResponse(status_code=200 if replayed else 201, content=confirmation.model_dump(mode="json"))


@router.get("/public/{slug}/availability", response_model=PublicAvailabilityResponse)
def get_availability(
    slug: str,
    arrival: date = Query(...),
    departure: date = Query(...),
    guests: int = Query(default=1, ge=1, le=20),
    db: Session = Depends(get_db),
) -> PublicAvailabilityResponse:
    return get_public_availability(
        db,
        slug=slug,
        arrival_date=arrival,
        departure_date=departure,
        guests=guests,
    )


@router.post("/public/{slug}/reservations", status_code=status.HTTP_201_CREATED)
def post_public_reservation(
    slug: str,
    payload: PublicReservationCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> JSONResponse:
    reservation, replayed = create_public_reservation(
        db,
        slug=slug,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED,
        content=reservation.model_dump(mode="json"),
    )


@router.get("/hotels/{hotel_id}/reservations", response_model=ReservationListResponse)
def get_reservations(
    from_date: date | None = Query(default=None),
    to_date: date | None = Query(default=None),
    reservation_status: ReservationStatusLiteral | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership(("owner", "manager", "reception"))),
    db: Session = Depends(get_db),
) -> ReservationListResponse:
    return list_hotel_reservations(
        db,
        hotel_id=ctx.hotel_id,
        from_date=from_date,
        to_date=to_date,
        status_filter=reservation_status,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hotels/{hotel_id}/reservations/{reservation_id}/cancel",
    response_model=ReservationOut,
)
def post_cancel_reservation(
    reservation_id: uuid.UUID,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception"))
    ),
    db: Session = Depends(get_db),
) -> ReservationOut:
    return cancel_hotel_reservation(
        db,
        hotel_id=ctx.hotel_id,
        reservation_id=reservation_id,
    )
