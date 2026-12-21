from __future__ import annotations

import hashlib
import json
import uuid
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.hotels.models import Room
from app.modules.orders.models import (
    InventoryItem,
    InventoryMovement,
    MenuItem,
    Order,
    OrderItem,
    Recipe,
)
from app.modules.orders.schemas import (
    GuestOrderCreate,
    MenuItemOut,
    MenuListResponse,
    OrderItemOut,
    OrderListResponse,
    OrderOut,
)
from app.modules.realtime.outbox import enqueue_outbox_event
from app.modules.realtime.publisher import dispatch_inline_if_enabled
from app.modules.reservations.models import Guest, Reservation
from app.modules.stays.models import Stay

ALLOWED_ORDER_TRANSITIONS: dict[str, set[str]] = {
    "placed": {"accepted", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"ready"},
    "ready": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}


def list_hotel_menu(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 100,
    offset: int = 0,
) -> MenuListResponse:
    base_stmt = select(MenuItem).where(MenuItem.hotel_id == hotel_id)
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    ingredient_shortage = (
        select(Recipe.id)
        .join(InventoryItem, (InventoryItem.id == Recipe.inventory_item_id) & (InventoryItem.hotel_id == Recipe.hotel_id))
        .where(
            Recipe.hotel_id == hotel_id,
            Recipe.menu_item_id == MenuItem.id,
            InventoryItem.quantity < Recipe.quantity_per_item,
        )
        .exists()
    )
    rows = session.execute(
        base_stmt.add_columns(~ingredient_shortage)
        .order_by(MenuItem.name.asc()).limit(limit).offset(offset)
    ).all()
    return MenuListResponse(
        items=[
            MenuItemOut.model_validate(item).model_copy(update={"available": item.available and has_stock})
            for item, has_stock in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _canonical_order_hash(aggregated_items: dict[uuid.UUID, int]) -> str:
    canonical = [
        {"menu_item_id": str(mid), "quantity": qty}
        for mid, qty in sorted(aggregated_items.items(), key=lambda x: str(x[0]))
    ]
    encoded = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _hydrate_orders(
    session: Session, *, hotel_id: uuid.UUID, orders: list[Order]
) -> list[OrderOut]:
    if not orders:
        return []

    stay_ids = {o.stay_id for o in orders}
    order_ids = [o.id for o in orders]

    stay_rows = session.execute(
        select(Stay.id, Room.number, Guest.name)
        .join(Room, (Room.id == Stay.room_id) & (Room.hotel_id == Stay.hotel_id))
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
        .where(Stay.hotel_id == hotel_id, Stay.id.in_(stay_ids))
    ).all()
    stay_meta = {sid: (room_num, guest_name) for sid, room_num, guest_name in stay_rows}

    item_rows = session.execute(
        select(OrderItem, MenuItem.name)
        .join(
            MenuItem,
            (MenuItem.id == OrderItem.menu_item_id)
            & (MenuItem.hotel_id == OrderItem.hotel_id),
        )
        .where(OrderItem.hotel_id == hotel_id, OrderItem.order_id.in_(order_ids))
        .order_by(MenuItem.name.asc())
    ).all()
    items_by_order: dict[uuid.UUID, list[OrderItemOut]] = defaultdict(list)
    for oi, menu_name in item_rows:
        items_by_order[oi.order_id].append(
            OrderItemOut(
                id=oi.id,
                menu_item_id=oi.menu_item_id,
                menu_item_name=menu_name,
                quantity=oi.quantity,
                unit_price_snapshot=oi.unit_price_snapshot,
                line_total_paise=oi.quantity * oi.unit_price_snapshot,
            )
        )

    result: list[OrderOut] = []
    for o in orders:
        room_num, guest_name = stay_meta.get(o.stay_id, ("", ""))
        result.append(
            OrderOut(
                id=o.id,
                hotel_id=o.hotel_id,
                stay_id=o.stay_id,
                room_number=room_num,
                guest_name=guest_name,
                status=o.status,  # type: ignore[arg-type]
                total_paise=o.total_paise,
                items=items_by_order[o.id],
                created_at=o.created_at,
                updated_at=o.updated_at,
            )
        )
    return result


def _load_order_by_idempotency(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    idem_key: str,
    request_hash: str,
) -> OrderOut | None:
    existing = session.scalar(
        select(Order).where(
            Order.hotel_id == hotel_id,
            Order.stay_id == stay_id,
            Order.idempotency_key == idem_key,
        )
    )
    if existing is None:
        return None
    if existing.request_hash != request_hash:
        raise AppError(
            409,
            "idempotency_conflict",
            "Idempotency key was already used with a different order payload",
        )
    return _hydrate_orders(session, hotel_id=hotel_id, orders=[existing])[0]


def place_guest_order(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    payload: GuestOrderCreate,
    idempotency_key: str | None = None,
) -> tuple[OrderOut, bool]:
    """Place a room-service order, computing prices server-side and reserving stock atomically."""
    stay = session.scalar(
        select(Stay).where(
            Stay.id == stay_id,
            Stay.hotel_id == hotel_id,
            Stay.checked_out_at.is_(None),
        ).with_for_update()
    )
    if stay is None:
        raise AppError(401, "unauthenticated", "Active stay is required")

    aggregated: dict[uuid.UUID, int] = defaultdict(int)
    for line in payload.items:
        aggregated[line.menu_item_id] += line.quantity

    raw_idem = idempotency_key if idempotency_key is not None else payload.idempotency_key
    idem_key = raw_idem.strip() if raw_idem and raw_idem.strip() else None
    req_hash = _canonical_order_hash(aggregated)

    if idem_key is not None:
        replayed = _load_order_by_idempotency(
            session,
            hotel_id=hotel_id,
            stay_id=stay_id,
            idem_key=idem_key,
            request_hash=req_hash,
        )
        if replayed is not None:
            return replayed, True

    menu_ids = list(aggregated.keys())
    menu_items = session.scalars(
        select(MenuItem).where(
            MenuItem.hotel_id == hotel_id,
            MenuItem.id.in_(menu_ids),
        )
    ).all()
    menu_by_id = {m.id: m for m in menu_items}

    if len(menu_by_id) != len(menu_ids):
        raise AppError(404, "not_found", "One or more menu items were not found")

    for mid, qty in aggregated.items():
        if qty < 1:
            raise AppError(400, "invalid_quantity", "Order item quantity must be positive")
        if not menu_by_id[mid].available:
            raise AppError(
                409,
                "menu_item_unavailable",
                f"Menu item '{menu_by_id[mid].name}' is currently unavailable",
            )

    total_paise = sum(menu_by_id[mid].price_paise * qty for mid, qty in aggregated.items())

    recipes = session.scalars(
        select(Recipe).where(
            Recipe.hotel_id == hotel_id,
            Recipe.menu_item_id.in_(menu_ids),
        )
    ).all()

    required_by_inv: dict[uuid.UUID, Decimal] = defaultdict(lambda: Decimal("0"))
    for r in recipes:
        qty = aggregated[r.menu_item_id]
        required_by_inv[r.inventory_item_id] += r.quantity_per_item * Decimal(qty)

    # Lock inventory rows in deterministic ID order to prevent deadlocks.
    locked_inv: dict[uuid.UUID, InventoryItem] = {}
    if required_by_inv:
        sorted_inv_ids = sorted(required_by_inv.keys())
        inv_rows = session.scalars(
            select(InventoryItem)
            .where(
                InventoryItem.hotel_id == hotel_id,
                InventoryItem.id.in_(sorted_inv_ids),
            )
            .order_by(InventoryItem.id.asc())
            .with_for_update()
        ).all()
        locked_inv = {item.id: item for item in inv_rows}
        for inv_id, needed in required_by_inv.items():
            inv_item = locked_inv.get(inv_id)
            if inv_item is None or inv_item.quantity < needed:
                item_name = inv_item.name if inv_item is not None else str(inv_id)
                raise AppError(
                    409,
                    "insufficient_stock",
                    f"Insufficient stock for '{item_name}'",
                )

    order = Order(
        hotel_id=hotel_id,
        stay_id=stay_id,
        status="placed",
        total_paise=total_paise,
        idempotency_key=idem_key,
        request_hash=req_hash if idem_key is not None else None,
    )
    session.add(order)

    try:
        session.flush()

        for mid, qty in sorted(aggregated.items(), key=lambda x: str(x[0])):
            session.add(
                OrderItem(
                    hotel_id=hotel_id,
                    order_id=order.id,
                    menu_item_id=mid,
                    quantity=qty,
                    unit_price_snapshot=menu_by_id[mid].price_paise,
                )
            )

        for inv_id in sorted(required_by_inv.keys()):
            needed = required_by_inv[inv_id]
            locked_inv[inv_id].quantity -= needed
            session.add(
                InventoryMovement(
                    hotel_id=hotel_id,
                    item_id=inv_id,
                    delta=-needed,
                    reason="order_reserve",
                    source_id=order.id,
                )
            )

        enqueue_outbox_event(
            session,
            hotel_id=hotel_id,
            event_type="order.placed",
            entity_id=order.id,
            stay_id=stay_id,
            version=1,
        )
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        if idem_key is not None:
            replayed = _load_order_by_idempotency(
                session,
                hotel_id=hotel_id,
                stay_id=stay_id,
                idem_key=idem_key,
                request_hash=req_hash,
            )
            if replayed is not None:
                return replayed, True
        raise AppError(409, "insufficient_stock", "Order could not be placed due to conflict") from exc

    dispatch_inline_if_enabled(session)
    session.refresh(order)
    return _hydrate_orders(session, hotel_id=hotel_id, orders=[order])[0], False


def list_guest_orders(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> OrderListResponse:
    base_stmt = select(Order).where(
        Order.hotel_id == hotel_id, Order.stay_id == stay_id
    )
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    orders = session.scalars(
        base_stmt.order_by(Order.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return OrderListResponse(
        items=_hydrate_orders(session, hotel_id=hotel_id, orders=list(orders)),
        total=total,
        limit=limit,
        offset=offset,
    )


def list_hotel_orders(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    status_filter: str | None = None,
    scope: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> OrderListResponse:
    base_stmt = select(Order).where(Order.hotel_id == hotel_id)
    if scope == "active":
        base_stmt = base_stmt.where(Order.status.in_(("placed", "accepted", "preparing", "ready")))
    elif scope == "history":
        base_stmt = base_stmt.where(Order.status.in_(("delivered", "cancelled")))
    if status_filter is not None:
        base_stmt = base_stmt.where(Order.status == status_filter)
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    sort_key = (Order.created_at.desc(), Order.id.desc()) if scope == "history" else (Order.created_at.asc(), Order.id.asc())
    orders = session.scalars(base_stmt.order_by(*sort_key).limit(limit).offset(offset)).all()
    return OrderListResponse(
        items=_hydrate_orders(session, hotel_id=hotel_id, orders=list(orders)),
        total=total,
        limit=limit,
        offset=offset,
    )


def transition_order_status(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    order_id: uuid.UUID,
    target_status: str,
) -> OrderOut:
    order = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.hotel_id == hotel_id)
        .with_for_update()
    )
    if order is None:
        raise AppError(404, "not_found", "Order not found")

    allowed = ALLOWED_ORDER_TRANSITIONS.get(order.status, set())
    if target_status not in allowed:
        raise AppError(
            409,
            "invalid_transition",
            f"Cannot transition order from '{order.status}' to '{target_status}'",
        )

    if target_status == "cancelled":
        reserves = session.scalars(
            select(InventoryMovement).where(
                InventoryMovement.hotel_id == hotel_id,
                InventoryMovement.source_id == order.id,
                InventoryMovement.reason == "order_reserve",
            )
        ).all()
        if reserves:
            inv_ids = sorted({m.item_id for m in reserves})
            inv_rows = session.scalars(
                select(InventoryItem)
                .where(
                    InventoryItem.hotel_id == hotel_id,
                    InventoryItem.id.in_(inv_ids),
                )
                .order_by(InventoryItem.id.asc())
                .with_for_update()
            ).all()
            inv_by_id = {item.id: item for item in inv_rows}
            for mov in sorted(reserves, key=lambda m: m.item_id):
                restore_qty = -mov.delta
                if restore_qty > 0:
                    inv_by_id[mov.item_id].quantity += restore_qty
                    session.add(
                        InventoryMovement(
                            hotel_id=hotel_id,
                            item_id=mov.item_id,
                            delta=restore_qty,
                            reason="order_cancel_restore",
                            source_id=order.id,
                        )
                    )

    order.status = target_status
    enqueue_outbox_event(
        session,
        hotel_id=hotel_id,
        event_type="order.transitioned",
        entity_id=order.id,
        stay_id=order.stay_id,
    )
    session.commit()
    dispatch_inline_if_enabled(session)
    session.refresh(order)
    return _hydrate_orders(session, hotel_id=hotel_id, orders=[order])[0]
