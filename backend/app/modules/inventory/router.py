from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.modules.auth.dependencies import HotelContext, require_hotel_membership
from app.modules.inventory.schemas import (
    InventoryAdjustRequest,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    InventoryListResponse,
    InventoryMovementListResponse,
)
from app.modules.inventory.service import (
    adjust_inventory_item,
    create_inventory_item,
    delete_inventory_item,
    list_inventory_items,
    list_inventory_movements,
    update_inventory_item,
)

router = APIRouter(tags=["inventory"])


@router.get("/hotels/{hotel_id}/inventory", response_model=InventoryListResponse)
def get_hotel_inventory(
    low_stock_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "kitchen"))
    ),
    db: Session = Depends(get_db),
) -> InventoryListResponse:
    return list_inventory_items(
        db,
        hotel_id=ctx.hotel_id,
        low_stock_only=low_stock_only,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/hotels/{hotel_id}/inventory",
    response_model=InventoryItemOut,
    status_code=status.HTTP_201_CREATED,
)
def post_hotel_inventory(
    payload: InventoryItemCreate,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> InventoryItemOut:
    return create_inventory_item(
        db,
        hotel_id=ctx.hotel_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
        payload=payload,
    )


@router.patch(
    "/hotels/{hotel_id}/inventory/{item_id}",
    response_model=InventoryItemOut,
)
def patch_hotel_inventory(
    item_id: uuid.UUID,
    payload: InventoryItemUpdate,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> InventoryItemOut:
    return update_inventory_item(
        db,
        hotel_id=ctx.hotel_id,
        item_id=item_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
        payload=payload,
    )


@router.post(
    "/hotels/{hotel_id}/inventory/{item_id}/adjust",
    response_model=InventoryItemOut,
)
def post_adjust_hotel_inventory(
    item_id: uuid.UUID,
    payload: InventoryAdjustRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> InventoryItemOut:
    return adjust_inventory_item(
        db,
        hotel_id=ctx.hotel_id,
        item_id=item_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
        payload=payload,
        idempotency_key=idempotency_key,
    )


@router.get(
    "/hotels/{hotel_id}/inventory/{item_id}/movements",
    response_model=InventoryMovementListResponse,
)
def get_hotel_inventory_movements(
    item_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: HotelContext = Depends(
        require_hotel_membership(("owner", "manager", "kitchen"))
    ),
    db: Session = Depends(get_db),
) -> InventoryMovementListResponse:
    return list_inventory_movements(
        db,
        hotel_id=ctx.hotel_id,
        item_id=item_id,
        limit=limit,
        offset=offset,
    )


@router.delete("/hotels/{hotel_id}/inventory/{item_id}")
def delete_hotel_inventory(
    item_id: uuid.UUID,
    ctx: HotelContext = Depends(require_hotel_membership(("owner",))),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return delete_inventory_item(
        db,
        hotel_id=ctx.hotel_id,
        item_id=item_id,
        actor_auth_user_id=ctx.user.user_id,
        actor_role=ctx.role,
    )
