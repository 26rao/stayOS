from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.auth.models import Membership
from app.modules.hotels.models import Hotel, Room, RoomType
from app.modules.hotels.schemas import (
    HotelListResponse,
    HotelOut,
    RoomCreate,
    RoomListResponse,
    RoomOut,
    RoomTypeListResponse,
    RoomTypeOut,
    RoomUpdate,
)


def list_user_hotels(
    session: Session,
    *,
    auth_user_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> HotelListResponse:
    base_stmt = (
        select(Hotel, Membership.role)
        .join(Membership, Membership.hotel_id == Hotel.id)
        .where(
            Membership.auth_user_id == auth_user_id,
            Membership.active.is_(True),
            Hotel.active.is_(True),
        )
    )
    total = session.scalar(
        select(func.count()).select_from(base_stmt.subquery())
    ) or 0
    rows = session.execute(
        base_stmt.order_by(Hotel.name.asc()).limit(limit).offset(offset)
    ).all()
    items = [
        HotelOut(
            id=hotel.id,
            name=hotel.name,
            slug=hotel.slug,
            timezone=hotel.timezone,
            currency=hotel.currency,
            active=hotel.active,
            role=role,
        )
        for hotel, role in rows
    ]
    return HotelListResponse(items=items, total=total, limit=limit, offset=offset)


def list_hotel_room_types(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> RoomTypeListResponse:
    base_stmt = select(RoomType).where(RoomType.hotel_id == hotel_id)
    total = session.scalar(
        select(func.count()).select_from(base_stmt.subquery())
    ) or 0
    rows = session.scalars(
        base_stmt.order_by(RoomType.name.asc()).limit(limit).offset(offset)
    ).all()
    return RoomTypeListResponse(
        items=[RoomTypeOut.model_validate(rt) for rt in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _to_room_out(room: Room, room_type: RoomType) -> RoomOut:
    return RoomOut(
        id=room.id,
        hotel_id=room.hotel_id,
        type_id=room.type_id,
        room_type_name=room_type.name,
        capacity=room_type.capacity,
        nightly_rate_paise=room_type.nightly_rate_paise,
        number=room.number,
        operational_status=room.operational_status,  # type: ignore[arg-type]
        created_at=room.created_at,
        updated_at=room.updated_at,
    )


def list_hotel_rooms(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> RoomListResponse:
    base_stmt = (
        select(Room, RoomType)
        .join(
            RoomType,
            (RoomType.id == Room.type_id) & (RoomType.hotel_id == Room.hotel_id),
        )
        .where(Room.hotel_id == hotel_id)
    )
    total = session.scalar(
        select(func.count()).select_from(base_stmt.subquery())
    ) or 0
    rows = session.execute(
        base_stmt.order_by(Room.number.asc()).limit(limit).offset(offset)
    ).all()
    return RoomListResponse(
        items=[_to_room_out(room, rt) for room, rt in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _get_hotel_room_type(
    session: Session, *, hotel_id: uuid.UUID, type_id: uuid.UUID
) -> RoomType:
    room_type = session.scalar(
        select(RoomType).where(
            RoomType.id == type_id,
            RoomType.hotel_id == hotel_id,
        )
    )
    if room_type is None:
        raise AppError(404, "not_found", "Room type not found for this hotel")
    return room_type


def create_hotel_room(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    payload: RoomCreate,
) -> RoomOut:
    number = payload.number.strip()
    if not number:
        raise AppError(400, "invalid_room_number", "Room number cannot be blank")

    room_type = _get_hotel_room_type(
        session, hotel_id=hotel_id, type_id=payload.type_id
    )
    room = Room(
        hotel_id=hotel_id,
        type_id=room_type.id,
        number=number,
        operational_status=payload.operational_status,
    )
    session.add(room)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409, "conflict", f"Room '{number}' already exists in this hotel"
        ) from exc
    session.refresh(room)
    return _to_room_out(room, room_type)


def update_hotel_room(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    room_id: uuid.UUID,
    actor_role: str,
    payload: RoomUpdate,
) -> RoomOut:
    if (payload.number is not None or payload.type_id is not None) and actor_role != "owner":
        raise AppError(
            403,
            "forbidden",
            "Only hotel owners can change room number or room type",
        )

    room = session.scalar(
        select(Room).where(Room.id == room_id, Room.hotel_id == hotel_id)
    )
    if room is None:
        raise AppError(404, "not_found", "Room not found")

    if payload.number is not None:
        number = payload.number.strip()
        if not number:
            raise AppError(400, "invalid_room_number", "Room number cannot be blank")
        room.number = number

    if payload.type_id is not None:
        room_type = _get_hotel_room_type(
            session, hotel_id=hotel_id, type_id=payload.type_id
        )
        room.type_id = room_type.id
    else:
        room_type = _get_hotel_room_type(
            session, hotel_id=hotel_id, type_id=room.type_id
        )

    if payload.operational_status is not None:
        room.operational_status = payload.operational_status

    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409, "conflict", f"Room '{room.number}' already exists in this hotel"
        ) from exc
    session.refresh(room)
    return _to_room_out(room, room_type)
