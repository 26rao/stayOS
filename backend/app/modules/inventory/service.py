from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.analytics.service import record_audit_log
from app.modules.inventory.schemas import (
    InventoryAdjustRequest,
    InventoryItemCreate,
    InventoryItemOut,
    InventoryItemUpdate,
    InventoryListResponse,
    InventoryMovementListResponse,
    InventoryMovementOut,
)
from app.modules.orders.models import InventoryItem, InventoryMovement, Recipe


def _to_item_out(item: InventoryItem) -> InventoryItemOut:
    return InventoryItemOut(
        id=item.id,
        hotel_id=item.hotel_id,
        name=item.name,
        unit=item.unit,
        quantity=item.quantity,
        reorder_threshold=item.reorder_threshold,
        is_low_stock=item.quantity <= item.reorder_threshold,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def list_inventory_items(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    low_stock_only: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> InventoryListResponse:
    base_stmt = select(InventoryItem).where(InventoryItem.hotel_id == hotel_id)
    if low_stock_only:
        base_stmt = base_stmt.where(
            InventoryItem.quantity <= InventoryItem.reorder_threshold
        )
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.scalars(
        base_stmt.order_by(InventoryItem.name.asc()).limit(limit).offset(offset)
    ).all()
    return InventoryListResponse(
        items=[_to_item_out(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def create_inventory_item(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
    payload: InventoryItemCreate,
) -> InventoryItemOut:
    name = payload.name.strip()
    unit = payload.unit.strip()
    if not name or not unit:
        raise AppError(400, "invalid_payload", "name and unit cannot be blank")

    item = InventoryItem(
        hotel_id=hotel_id,
        name=name,
        unit=unit,
        quantity=payload.quantity,
        reorder_threshold=payload.reorder_threshold,
    )
    session.add(item)
    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409,
            "duplicate_inventory_item",
            f"Inventory item '{name}' already exists for this hotel",
        ) from exc

    if payload.quantity > 0:
        session.add(
            InventoryMovement(
                hotel_id=hotel_id,
                item_id=item.id,
                delta=payload.quantity,
                reason="restock",
                source_id=uuid.uuid4(),
            )
        )

    record_audit_log(
        session,
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action="inventory.created",
        entity_type="inventory_item",
        entity_id=item.id,
        metadata={
            "name": item.name,
            "unit": item.unit,
            "initial_quantity": str(item.quantity),
            "reorder_threshold": str(item.reorder_threshold),
        },
    )
    session.commit()
    session.refresh(item)
    return _to_item_out(item)


def update_inventory_item(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    item_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
    payload: InventoryItemUpdate,
) -> InventoryItemOut:
    item = session.scalar(
        select(InventoryItem)
        .where(InventoryItem.id == item_id, InventoryItem.hotel_id == hotel_id)
        .with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "Inventory item not found")

    changes: dict[str, dict[str, str]] = {}
    if payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise AppError(400, "invalid_payload", "name cannot be blank")
        if clean_name != item.name:
            changes["name"] = {"from": item.name, "to": clean_name}
            item.name = clean_name
    if payload.unit is not None:
        clean_unit = payload.unit.strip()
        if not clean_unit:
            raise AppError(400, "invalid_payload", "unit cannot be blank")
        if clean_unit != item.unit:
            changes["unit"] = {"from": item.unit, "to": clean_unit}
            item.unit = clean_unit
    if payload.reorder_threshold is not None:
        if payload.reorder_threshold != item.reorder_threshold:
            changes["reorder_threshold"] = {
                "from": str(item.reorder_threshold),
                "to": str(payload.reorder_threshold),
            }
            item.reorder_threshold = payload.reorder_threshold

    try:
        session.flush()
    except IntegrityError as exc:
        session.rollback()
        raise AppError(
            409,
            "duplicate_inventory_item",
            f"Inventory item '{item.name}' already exists for this hotel",
        ) from exc

    if changes:
        record_audit_log(
            session,
            hotel_id=hotel_id,
            actor_auth_user_id=actor_auth_user_id,
            actor_role=actor_role,
            action="inventory.updated",
            entity_type="inventory_item",
            entity_id=item.id,
            metadata={"changes": changes},
        )
    session.commit()
    session.refresh(item)
    return _to_item_out(item)


def adjust_inventory_item(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    item_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
    payload: InventoryAdjustRequest,
    idempotency_key: str | None = None,
) -> InventoryItemOut:
    if payload.delta == Decimal("0"):
        raise AppError(400, "invalid_adjustment", "delta must be non-zero")
    if payload.reason == "restock" and payload.delta < Decimal("0"):
        raise AppError(
            400, "invalid_adjustment", "restock delta must be positive"
        )

    item = session.scalar(
        select(InventoryItem)
        .where(InventoryItem.id == item_id, InventoryItem.hotel_id == hotel_id)
        .with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "Inventory item not found")

    if idempotency_key:
        clean_key = idempotency_key.strip()
        source_id = uuid.uuid5(
            uuid.NAMESPACE_URL, f"{hotel_id}:{item.id}:{clean_key}"
        )
        existing_mov = session.scalar(
            select(InventoryMovement).where(
                InventoryMovement.hotel_id == hotel_id,
                InventoryMovement.source_id == source_id,
                InventoryMovement.item_id == item.id,
            )
        )
        if existing_mov is not None:
            if (
                existing_mov.delta != payload.delta
                or existing_mov.reason != payload.reason
            ):
                raise AppError(
                    409,
                    "idempotency_conflict",
                    "Idempotency-Key reused with different adjustment payload",
                )
            return _to_item_out(item)
    else:
        source_id = uuid.uuid4()

    previous_qty = item.quantity
    new_qty = previous_qty + payload.delta
    if new_qty < Decimal("0"):
        raise AppError(
            400,
            "insufficient_stock",
            f"Adjustment would make stock negative ({new_qty} {item.unit})",
        )

    item.quantity = new_qty
    session.add(
        InventoryMovement(
            hotel_id=hotel_id,
            item_id=item.id,
            delta=payload.delta,
            reason=payload.reason,
            source_id=source_id,
        )
    )
    record_audit_log(
        session,
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action="inventory.adjusted",
        entity_type="inventory_item",
        entity_id=item.id,
        metadata={
            "item_name": item.name,
            "previous_quantity": str(previous_qty),
            "delta": str(payload.delta),
            "new_quantity": str(new_qty),
            "reason": payload.reason,
            "note": (payload.note or "").strip() or None,
        },
    )
    session.commit()
    session.refresh(item)
    return _to_item_out(item)


def delete_inventory_item(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    item_id: uuid.UUID,
    actor_auth_user_id: uuid.UUID,
    actor_role: str,
) -> dict[str, object]:
    item = session.scalar(
        select(InventoryItem)
        .where(InventoryItem.id == item_id, InventoryItem.hotel_id == hotel_id)
        .with_for_update()
    )
    if item is None:
        raise AppError(404, "not_found", "Inventory item not found")

    recipe_ref = session.scalar(
        select(Recipe.id).where(
            Recipe.hotel_id == hotel_id, Recipe.inventory_item_id == item.id
        )
    )
    movement_ref = session.scalar(
        select(InventoryMovement.id).where(
            InventoryMovement.hotel_id == hotel_id,
            InventoryMovement.item_id == item.id,
        )
    )
    if recipe_ref is not None or movement_ref is not None:
        raise AppError(
            409,
            "inventory_in_use",
            "Cannot delete inventory item referenced by recipes or stock movements",
        )

    snapshot = {"name": item.name, "unit": item.unit, "quantity": str(item.quantity)}
    session.delete(item)
    record_audit_log(
        session,
        hotel_id=hotel_id,
        actor_auth_user_id=actor_auth_user_id,
        actor_role=actor_role,
        action="inventory.deleted",
        entity_type="inventory_item",
        entity_id=item_id,
        metadata=snapshot,
    )
    session.commit()
    return {"deleted": True, "id": str(item_id)}


def list_inventory_movements(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    item_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> InventoryMovementListResponse:
    exists = session.scalar(
        select(InventoryItem.id).where(
            InventoryItem.id == item_id, InventoryItem.hotel_id == hotel_id
        )
    )
    if exists is None:
        raise AppError(404, "not_found", "Inventory item not found")

    base_stmt = select(InventoryMovement).where(
        InventoryMovement.hotel_id == hotel_id,
        InventoryMovement.item_id == item_id,
    )
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    rows = session.scalars(
        base_stmt.order_by(InventoryMovement.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return InventoryMovementListResponse(
        items=[InventoryMovementOut.model_validate(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )
