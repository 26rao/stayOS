from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.orders.schemas import (
    GuestOrderCreate,
    MenuListResponse,
    OrderListResponse,
    OrderOut,
    OrderStatusLiteral,
    OrderTransitionRequest,
)
from app.modules.orders.service import (
    list_guest_orders,
    list_hotel_menu,
    list_hotel_orders,
    place_guest_order,
    transition_order_status,
)
from app.modules.stays.dependencies import get_current_guest
from app.modules.stays.schemas import GuestMeOut

router = APIRouter(tags=["orders"])


@router.get("/guest/menu", response_model=MenuListResponse)
def get_guest_menu(
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> MenuListResponse:
    return list_hotel_menu(
        db, hotel_id=guest.hotel_id, limit=limit, offset=offset
    )


@router.post("/guest/orders", status_code=status.HTTP_201_CREATED)
def post_guest_order(
    payload: GuestOrderCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> JSONResponse:
    order, replayed = place_guest_order(
        db,
        hotel_id=guest.hotel_id,
        stay_id=guest.stay_id,
        payload=payload,
        idempotency_key=idempotency_key,
    )
    return JSONResponse(
        status_code=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED,
        content=order.model_dump(mode="json"),
    )


@router.get("/guest/orders", response_model=OrderListResponse)
def get_guest_orders(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    guest: GuestMeOut = Depends(get_current_guest),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_guest_orders(
        db,
        hotel_id=guest.hotel_id,
        stay_id=guest.stay_id,
        limit=limit,
        offset=offset,
    )


@router.get("/hotels/{hotel_id}/orders", response_model=OrderListResponse)
def get_hotel_orders(
    order_status: OrderStatusLiteral | None = Query(default=None, alias="status"),
    scope: Literal["active", "history"] | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(require_hotel_membership()),
    db: Session = Depends(get_db),
) -> OrderListResponse:
    return list_hotel_orders(
        db,
        hotel_id=ctx.hotel_id,
        status_filter=order_status,
        scope=scope,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hotels/{hotel_id}/orders/{order_id}/transition",
    response_model=OrderOut,
)
def post_order_transition(
    order_id: uuid.UUID,
    payload: OrderTransitionRequest,
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "reception", "kitchen"))
    ),
    db: Session = Depends(get_db),
) -> OrderOut:
    return transition_order_status(
        db,
        hotel_id=ctx.hotel_id,
        order_id=order_id,
        target_status=payload.target_status,
    )
