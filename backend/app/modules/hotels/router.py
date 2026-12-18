import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import (
    HotelContext,
    get_current_user,
    require_hotel_membership,
)
from app.modules.auth.jwt import AuthenticatedUser
from app.modules.hotels.schemas import (
    HotelBookingPolicy,
    HotelListResponse,
    RoomCreate,
    RoomExtraBedPolicy,
    RoomListResponse,
    RoomOut,
    RoomTypeOut,
    RoomTypeListResponse,
    RoomUpdate,
)
from app.modules.reservations.booking_policy import update_booking_policy, update_room_extra_bed_policy
from app.modules.hotels.models import Hotel
from app.modules.hotels.service import (
    create_hotel_room,
    list_hotel_room_types,
    list_hotel_rooms,
    list_user_hotels,
    update_hotel_room,
)

router = APIRouter(tags=["hotels"])


@router.get("/hotels/{hotel_id}/booking-policy", response_model=HotelBookingPolicy)
def get_booking_policy(
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))), db: Session = Depends(get_db),
) -> HotelBookingPolicy:
    return HotelBookingPolicy.model_validate(db.get(Hotel, ctx.hotel_id))


@router.put("/hotels/{hotel_id}/booking-policy", response_model=HotelBookingPolicy)
def put_booking_policy(
    payload: HotelBookingPolicy,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))), db: Session = Depends(get_db),
) -> HotelBookingPolicy:
    return HotelBookingPolicy.model_validate(update_booking_policy(db, ctx.hotel_id, payload))


@router.put("/hotels/{hotel_id}/room-types/{type_id}/extra-bed-policy", response_model=RoomTypeOut)
def put_room_type_bed_policy(
    type_id: uuid.UUID, payload: RoomExtraBedPolicy,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))), db: Session = Depends(get_db),
) -> RoomTypeOut:
    return RoomTypeOut.model_validate(update_room_extra_bed_policy(db, ctx.hotel_id, type_id, payload))


@router.get("/hotels", response_model=HotelListResponse)
def get_my_hotels(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HotelListResponse:
    return list_user_hotels(
        db, auth_user_id=user.user_id, limit=limit, offset=offset
    )


@router.get("/hotels/{hotel_id}/room-types", response_model=RoomTypeListResponse)
def get_hotel_room_types(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership()),
    db: Session = Depends(get_db),
) -> RoomTypeListResponse:
    return list_hotel_room_types(
        db, hotel_id=ctx.hotel_id, limit=limit, offset=offset
    )


@router.get("/hotels/{hotel_id}/rooms", response_model=RoomListResponse)
def get_hotel_rooms(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership()),
    db: Session = Depends(get_db),
) -> RoomListResponse:
    return list_hotel_rooms(
        db, hotel_id=ctx.hotel_id, limit=limit, offset=offset
    )


@router.post(
    "/hotels/{hotel_id}/rooms",
    response_model=RoomOut,
    status_code=status.HTTP_201_CREATED,
)
def post_hotel_room(
    payload: RoomCreate,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> RoomOut:
    return create_hotel_room(db, hotel_id=ctx.hotel_id, payload=payload)


@router.patch(
    "/hotels/{hotel_id}/rooms/{room_id}",
    response_model=RoomOut,
)
def patch_hotel_room(
    room_id: uuid.UUID,
    payload: RoomUpdate,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception", "housekeeping"))
    ),
    db: Session = Depends(get_db),
) -> RoomOut:
    return update_hotel_room(
        db,
        hotel_id=ctx.hotel_id,
        room_id=room_id,
        actor_role=ctx.role,
        payload=payload,
    )
