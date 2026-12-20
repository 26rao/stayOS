from __future__ import annotations

import hashlib
import json
import re
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.models import AgentAction
from app.agents.schemas import (
    GUEST_ALLOWED_TOOLS,
    PUBLIC_BOOKING_ALLOWED_TOOLS,
    TOOL_ARG_MODELS,
    CheckAvailabilityArgs,
    ConfirmFoodOrderArgs,
    ConfirmReservationArgs,
    CreateServiceRequestArgs,
    GetMenuArgs,
    GetOrderStatusArgs,
    PrepareFoodOrderArgs,
    PrepareBookingOptionArgs,
    PrepareReservationArgs,
    SearchBookingOptionsArgs,
    SearchPolicyArgs,
)
from app.core.config import Settings
from app.core.errors import AppError
from app.modules.hotels.models import Hotel
from app.modules.operations.schemas import GuestServiceRequestCreate
from app.modules.operations.service import create_guest_service_request
from app.modules.orders.models import MenuItem
from app.modules.orders.schemas import GuestOrderCreate, OrderItemRequest
from app.modules.orders.service import (
    list_guest_orders,
    list_hotel_menu,
    place_guest_order,
)
from app.modules.reservations.booking_options import get_booking_options
from app.modules.reservations.groups import create_group_reservation
from app.modules.reservations.schemas import GroupReservationCreate, PublicReservationCreate
from app.modules.reservations.service import (
    create_public_reservation,
    get_public_availability,
)
from app.rag.service import query_hotel_knowledge

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{7,}\d)(?!\d)")
_TOKEN_RE = re.compile(r"\b(?:Bearer\s+[A-Za-z0-9._-]+|sk-[A-Za-z0-9]{12,}|gsk_[A-Za-z0-9]{20,})\b", re.I)


def redact_pii(text: str) -> str:
    masked = _TOKEN_RE.sub("[REDACTED_SECRET]", text)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    return masked[:1000]


def canonical_payload_hash(tool: str, payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        {"tool": tool, "payload": payload}, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class AgentActorContext:
    scope: str  # "guest" | "public_booking"
    hotel_id: uuid.UUID
    hotel_slug: str
    stay_id: uuid.UUID | None


@dataclass
class ToolOutcome:
    action_id: str
    tool: str
    status: str  # executed | pending_confirmation | replayed | failed | unauthorized | invalid_argument
    summary: dict[str, Any]
    validated_payload: dict[str, Any]
    payload_hash: str
    pending_summary_text: str | None = None
    pending_total_paise: int | None = None
    existing_action_row: AgentAction | None = None


def is_tool_authorized(scope: str, tool_name: str) -> bool:
    if scope == "guest":
        return tool_name in GUEST_ALLOWED_TOOLS
    if scope == "public_booking":
        return tool_name in PUBLIC_BOOKING_ALLOWED_TOOLS
    return False


def _record_or_replay_idempotent_action(
    session: Session,
    *,
    actor: AgentActorContext,
    action_id: str,
    tool: str,
    p_hash: str,
    conversation_id: uuid.UUID | None = None,
) -> ToolOutcome | None:
    existing = session.scalar(
        select(AgentAction).where(
            AgentAction.hotel_id == actor.hotel_id,
            AgentAction.action_id == action_id,
        )
    )
    if existing is None:
        return None
    if existing.payload_hash != p_hash or existing.tool != tool or (
        conversation_id is not None and existing.conversation_id != conversation_id
    ):
        return ToolOutcome(
            action_id=action_id,
            tool=tool,
            status="failed",
            summary={
                "code": "idempotency_conflict",
                "message": "Action ID was already used with different tool or arguments",
            },
            validated_payload={},
            payload_hash=p_hash,
            existing_action_row=existing,
        )
    pending_option = tool == "prepare_booking_option" and existing.status == "pending_confirmation"
    return ToolOutcome(
        action_id=action_id,
        tool=tool,
        status="pending_confirmation" if pending_option else "replayed",
        summary={**existing.result_summary, "replayed": True},
        validated_payload=existing.validated_payload_json,
        payload_hash=p_hash,
        pending_summary_text=existing.result_summary.get("review") if pending_option else None,
        pending_total_paise=existing.result_summary["booking_option"]["total_paise"] if pending_option else None,
        existing_action_row=existing,
    )


def execute_agent_tool(
    session: Session,
    *,
    actor: AgentActorContext,
    tool_name: str,
    raw_args: dict[str, Any],
    settings: Settings,
    explicit_action_id: str | None = None,
    confirmation_action_id: str | None = None,
    conversation_id: uuid.UUID | None = None,
) -> ToolOutcome:
    """Validate authorization, strict Pydantic arguments, idempotency, and delegate to domain services."""
    action_id = (explicit_action_id or "").strip() or f"act_{secrets.token_hex(8)}"

    # 1. Permission boundary check
    if not is_tool_authorized(actor.scope, tool_name):
        p_hash = canonical_payload_hash(tool_name, raw_args)
        return ToolOutcome(
            action_id=action_id,
            tool=tool_name,
            status="unauthorized",
            summary={
                "code": "unauthorized_tool",
                "message": f"Tool '{tool_name}' is not permitted for '{actor.scope}'",
            },
            validated_payload={},
            payload_hash=p_hash,
        )

    # 2. Strict Pydantic validation (extra='forbid' blocks hotel_id/stay_id/sql injection)
    arg_model = TOOL_ARG_MODELS.get(tool_name)
    if arg_model is None:
        return ToolOutcome(
            action_id=action_id,
            tool=tool_name,
            status="unauthorized",
            summary={"code": "unknown_tool", "message": f"Unknown tool '{tool_name}'"},
            validated_payload={},
            payload_hash=canonical_payload_hash(tool_name, {}),
        )
    try:
        parsed = arg_model.model_validate(raw_args)
    except ValidationError as exc:
        first_err = exc.errors()[0] if exc.errors() else {"msg": "Invalid arguments"}
        return ToolOutcome(
            action_id=action_id,
            tool=tool_name,
            status="invalid_argument",
            summary={
                "code": "invalid_argument",
                "message": str(first_err.get("msg", "Invalid tool arguments")),
            },
            validated_payload={},
            payload_hash=canonical_payload_hash(tool_name, raw_args),
        )

    parsed_dict = parsed.model_dump(mode="json")
    p_hash = canonical_payload_hash(tool_name, parsed_dict)

    # 3. Persistent idempotency replay check for explicit action IDs on non-confirm tools
    if explicit_action_id and tool_name not in ("confirm_food_order", "confirm_reservation"):
        replayed = _record_or_replay_idempotent_action(
            session,
            actor=actor,
            action_id=action_id,
            tool=tool_name,
            p_hash=p_hash,
            conversation_id=conversation_id if tool_name in ("search_booking_options", "prepare_booking_option") else None,
        )
        if replayed is not None:
            return replayed

    # 4. Execute tool inside domain services using strictly verified actor context
    try:
        if tool_name == "search_policy":
            assert isinstance(parsed, SearchPolicyArgs)
            res = query_hotel_knowledge(
                session,
                hotel_id=actor.hotel_id,
                query=parsed.query,
                top_k=parsed.top_k,
                settings=settings,
            )
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="executed",
                summary={
                    "answer": res.answer,
                    "abstained": res.abstained,
                    "citations": [c.model_dump(mode="json") for c in res.citations],
                },
                validated_payload=parsed_dict,
                payload_hash=p_hash,
            )

        if tool_name == "get_menu":
            assert isinstance(parsed, GetMenuArgs)
            menu = list_hotel_menu(session, hotel_id=actor.hotel_id, limit=100, offset=0)
            items = [
                {
                    "id": str(m.id),
                    "name": m.name,
                    "price_paise": m.price_paise,
                    "available": m.available,
                }
                for m in menu.items
                if (not parsed.available_only or m.available)
            ]
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="executed",
                summary={"items": items, "count": len(items)},
                validated_payload=parsed_dict,
                payload_hash=p_hash,
            )

        if tool_name == "get_order_status":
            assert isinstance(parsed, GetOrderStatusArgs)
            assert actor.stay_id is not None
            orders = list_guest_orders(
                session,
                hotel_id=actor.hotel_id,
                stay_id=actor.stay_id,
                limit=parsed.limit,
                offset=0,
            )
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="executed",
                summary={
                    "orders": [
                        {
                            "id": str(o.id),
                            "status": o.status,
                            "total_paise": o.total_paise,
                            "items": [
                                f"{i.quantity}x {i.menu_item_name}" for i in o.items
                            ],
                        }
                        for o in orders.items
                    ]
                },
                validated_payload=parsed_dict,
                payload_hash=p_hash,
            )

        if tool_name == "create_service_request":
            assert isinstance(parsed, CreateServiceRequestArgs)
            assert actor.stay_id is not None
            created = create_guest_service_request(
                session,
                hotel_id=actor.hotel_id,
                stay_id=actor.stay_id,
                payload=GuestServiceRequestCreate(
                    category=parsed.category,
                    description=parsed.description,
                    priority=parsed.priority,
                ),
            )
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="executed",
                summary={
                    "request_id": str(created.id),
                    "task_id": str(created.task_id) if created.task_id else None,
                    "category": created.category,
                    "department": created.department,
                    "status": created.status,
                },
                validated_payload=parsed_dict,
                payload_hash=p_hash,
            )

        if tool_name == "prepare_food_order":
            assert isinstance(parsed, PrepareFoodOrderArgs)
            hotel = session.get(Hotel, actor.hotel_id)
            currency = hotel.currency if hotel else "INR"
            all_menu = session.scalars(
                select(MenuItem).where(MenuItem.hotel_id == actor.hotel_id)
            ).all()
            by_id = {m.id: m for m in all_menu}
            by_name = {m.name.lower(): m for m in all_menu}

            resolved_lines: list[dict[str, Any]] = []
            total_paise = 0
            desc_parts: list[str] = []
            for item in parsed.items:
                menu_obj = (
                    by_id.get(item.menu_item_id)
                    if item.menu_item_id is not None
                    else by_name.get((item.item_name or "").strip().lower())
                )
                if menu_obj is None:
                    label = item.item_name or str(item.menu_item_id)
                    raise AppError(
                        404, "menu_item_not_found", f"Menu item '{label}' not found"
                    )
                if not menu_obj.available:
                    raise AppError(
                        409,
                        "menu_item_unavailable",
                        f"Menu item '{menu_obj.name}' is currently unavailable",
                    )
                line_total = menu_obj.price_paise * item.quantity
                total_paise += line_total
                desc_parts.append(f"{item.quantity}x {menu_obj.name}")
                resolved_lines.append(
                    {
                        "menu_item_id": str(menu_obj.id),
                        "menu_item_name": menu_obj.name,
                        "quantity": item.quantity,
                        "unit_price_paise": menu_obj.price_paise,
                    }
                )

            validated_payload = {"items": resolved_lines, "total_paise": total_paise}
            pending_hash = canonical_payload_hash(tool_name, validated_payload)
            summary_txt = f"Room service order ({', '.join(desc_parts)}) — Total ₹{total_paise / 100:.0f}"
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="pending_confirmation",
                summary={
                    "action_id": action_id,
                    "items": resolved_lines,
                    "total_paise": total_paise,
                    "currency": currency,
                    "requires_confirmation": True,
                },
                validated_payload=validated_payload,
                payload_hash=pending_hash,
                pending_summary_text=summary_txt,
                pending_total_paise=total_paise,
            )

        if tool_name == "confirm_food_order":
            assert isinstance(parsed, ConfirmFoodOrderArgs)
            assert actor.stay_id is not None
            pending = session.scalar(
                select(AgentAction)
                .where(
                    AgentAction.hotel_id == actor.hotel_id,
                    AgentAction.action_id == parsed.action_id,
                    AgentAction.tool == "prepare_food_order",
                )
                .with_for_update()
            )
            if pending is None or pending.stay_id != actor.stay_id:
                raise AppError(
                    404, "pending_action_not_found", "Pending order action not found"
                )
            if pending.status == "executed":
                return ToolOutcome(
                    action_id=pending.action_id,
                    tool=tool_name,
                    status="replayed",
                    summary={**pending.result_summary, "replayed": True},
                    validated_payload=pending.validated_payload_json,
                    payload_hash=pending.payload_hash,
                    existing_action_row=pending,
                )
            if pending.status != "pending_confirmation":
                raise AppError(
                    409,
                    "invalid_action_state",
                    f"Order action cannot be confirmed from '{pending.status}'",
                )

            order_items = [
                OrderItemRequest(
                    menu_item_id=uuid.UUID(line["menu_item_id"]),
                    quantity=int(line["quantity"]),
                )
                for line in pending.validated_payload_json["items"]
            ]
            order_out, was_replayed = place_guest_order(
                session,
                hotel_id=actor.hotel_id,
                stay_id=actor.stay_id,
                payload=GuestOrderCreate(
                    items=order_items, idempotency_key=pending.action_id
                ),
                idempotency_key=pending.action_id,
            )
            result_summary = {
                "order_id": str(order_out.id),
                "status": order_out.status,
                "total_paise": order_out.total_paise,
                "replayed": was_replayed,
            }
            pending.status = "executed"
            pending.result_summary = result_summary
            sanitized_vp = dict(pending.validated_payload_json)
            for k in ("guest_email", "guest_phone"):
                if sanitized_vp.get(k):
                    sanitized_vp[k] = "[REDACTED]"
            pending.validated_payload_json = sanitized_vp
            session.flush()
            return ToolOutcome(
                action_id=pending.action_id,
                tool=tool_name,
                status="replayed" if was_replayed else "executed",
                summary=result_summary,
                validated_payload=pending.validated_payload_json,
                payload_hash=pending.payload_hash,
                existing_action_row=pending,
            )

        if tool_name == "check_availability":
            assert isinstance(parsed, CheckAvailabilityArgs)
            avail = get_public_availability(
                session,
                slug=actor.hotel_slug,
                arrival_date=parsed.arrival_date,
                departure_date=parsed.departure_date,
                guests=parsed.guests,
            )
            alternatives = []
            if not avail.available_rooms:
                recovery = get_booking_options(session, slug=actor.hotel_slug, arrival=parsed.arrival_date,
                    departure=parsed.departure_date, guests=parsed.guests)
                alternatives = recovery.model_dump(mode="json")["options"]
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="executed",
                summary={
                    "arrival_date": avail.arrival_date.isoformat(),
                    "departure_date": avail.departure_date.isoformat(),
                    "nights": avail.nights,
                    "currency": avail.currency,
                    "options": alternatives,
                    "available_rooms": [
                        {
                            "room_id": str(r.room_id),
                            "room_number": r.room_number,
                            "room_type_name": r.room_type_name,
                            "capacity": r.capacity,
                            "estimated_total_paise": r.estimated_total_paise,
                        }
                        for r in avail.available_rooms
                    ],
                },
                validated_payload=parsed_dict,
                payload_hash=p_hash,
            )

        if tool_name in ("search_booking_options", "prepare_booking_option"):
            assert isinstance(parsed, SearchBookingOptionsArgs)
            recovery = get_booking_options(session, slug=actor.hotel_slug, arrival=parsed.arrival_date,
                departure=parsed.departure_date, guests=parsed.guests)
            options = [option for option in recovery.options if parsed.kind is None or option.kind == parsed.kind]
            if tool_name == "search_booking_options":
                return ToolOutcome(
                    action_id=action_id, tool=tool_name, status="executed",
                    summary={"options": [option.model_dump(mode="json") for option in options], "currency": recovery.currency},
                    validated_payload=parsed_dict, payload_hash=p_hash,
                )

            assert isinstance(parsed, PrepareBookingOptionArgs)
            previous_options = None
            if conversation_id is not None:
                recent_searches = session.scalars(
                    select(AgentAction).where(
                        AgentAction.hotel_id == actor.hotel_id,
                        AgentAction.conversation_id == conversation_id,
                        AgentAction.stay_id.is_(None),
                        AgentAction.tool.in_(("search_booking_options", "check_availability")),
                        AgentAction.status == "executed",
                    ).order_by(AgentAction.created_at.desc(), AgentAction.id.desc()).limit(4)
                ).all()
                last_quote = next((row for row in recent_searches if row.result_summary.get("options")), None)
                if last_quote is not None:
                    if last_quote.created_at < datetime.now(timezone.utc) - timedelta(minutes=20):
                        raise AppError(409, "option_unavailable", "That quote expired. Search again before choosing a room.")
                    query = last_quote.validated_payload_json
                    if any(query.get(field) != parsed_dict[field] for field in ("arrival_date", "departure_date", "guests")):
                        raise AppError(409, "option_unavailable", "Search again with the updated dates or guest count before selecting an option.")
                    previous_options = last_quote.result_summary["options"]

            if previous_options is not None:
                if parsed.option_number > len(previous_options):
                    raise AppError(409, "option_unavailable", "That option was not in the last quote. Search for updated options.")
                selected_quote = previous_options[parsed.option_number - 1]
                if parsed.kind is not None and selected_quote.get("kind") != parsed.kind:
                    raise AppError(409, "option_unavailable", "That option does not match the requested room arrangement. Search for updated options.")
                option = next((entry for entry in options if entry.model_dump(mode="json") == selected_quote), None)
                if option is None:
                    raise AppError(409, "option_unavailable", "That option or price has changed. Search for updated options.")
            elif parsed.option_number > len(options):
                raise AppError(409, "option_unavailable", "This option is no longer listed. Search for updated options.")
            else:
                option = options[parsed.option_number - 1]
            booking = GroupReservationCreate(
                arrival_date=option.arrival_date, departure_date=option.departure_date, guests=parsed.guests,
                rooms=option.rooms, expected_total_paise=option.total_paise, guest_name=parsed.guest_name,
                guest_email=parsed.guest_email, guest_phone=parsed.guest_phone,
            )
            details = ", ".join(
                f"Room {room.room_number} for {room.guests} guest(s), {room.arrival_date} to {room.departure_date}"
                + (f", {room.extra_beds} extra bed(s)" if room.extra_beds else "") for room in option.rooms
            )
            if option.kind == "split":
                details += ". Includes one room change"
            review = f"{details}. {recovery.currency} {option.total_paise / 100:.2f} total"
            return ToolOutcome(
                action_id=action_id, tool=tool_name, status="pending_confirmation",
                summary={"action_id": action_id, "booking_option": option.model_dump(mode="json"), "currency": recovery.currency, "review": review},
                validated_payload=booking.model_dump(mode="json"), payload_hash=p_hash,
                pending_summary_text=review,
                pending_total_paise=option.total_paise,
            )

        if tool_name == "prepare_reservation":
            assert isinstance(parsed, PrepareReservationArgs)
            avail = get_public_availability(
                session,
                slug=actor.hotel_slug,
                arrival_date=parsed.arrival_date,
                departure_date=parsed.departure_date,
                guests=parsed.guests,
            )
            chosen_room = next(
                (
                    r
                    for r in avail.available_rooms
                    if (parsed.room_id and r.room_id == parsed.room_id)
                    or (
                        parsed.room_number
                        and r.room_number.lower() == parsed.room_number.strip().lower()
                    )
                ),
                None,
            )
            if chosen_room is None:
                raise AppError(
                    409,
                    "room_unavailable",
                    "Requested room is not available for those dates or guest count",
                )

            validated_payload = {
                "room_id": str(chosen_room.room_id),
                "room_number": chosen_room.room_number,
                "arrival_date": parsed.arrival_date.isoformat(),
                "departure_date": parsed.departure_date.isoformat(),
                "guests": parsed.guests,
                "guest_name": parsed.guest_name.strip(),
                "guest_email": parsed.guest_email,
                "guest_phone": parsed.guest_phone,
                "estimated_total_paise": chosen_room.estimated_total_paise,
            }
            pending_hash = canonical_payload_hash(tool_name, validated_payload)
            summary_txt = (
                f"Reservation for Room {chosen_room.room_number} ({chosen_room.room_type_name}, "
                f"{parsed.arrival_date.isoformat()} to {parsed.departure_date.isoformat()}) "
                f"— Est. ₹{chosen_room.estimated_total_paise / 100:.0f}"
            )
            return ToolOutcome(
                action_id=action_id,
                tool=tool_name,
                status="pending_confirmation",
                summary={
                    "action_id": action_id,
                    "room_id": str(chosen_room.room_id),
                    "room_number": chosen_room.room_number,
                    "arrival_date": parsed.arrival_date.isoformat(),
                    "departure_date": parsed.departure_date.isoformat(),
                    "estimated_total_paise": chosen_room.estimated_total_paise,
                    "currency": avail.currency,
                    "requires_confirmation": True,
                },
                validated_payload=validated_payload,
                payload_hash=pending_hash,
                pending_summary_text=summary_txt,
                pending_total_paise=chosen_room.estimated_total_paise,
            )

        if tool_name == "confirm_reservation":
            assert isinstance(parsed, ConfirmReservationArgs)
            if confirmation_action_id != parsed.action_id or conversation_id is None:
                raise AppError(403, "explicit_confirmation_required", "Use the confirmation control for this booking option")
            pending = session.scalar(
                select(AgentAction)
                .where(
                    AgentAction.hotel_id == actor.hotel_id,
                    AgentAction.action_id == parsed.action_id,
                    AgentAction.conversation_id == conversation_id,
                    AgentAction.tool.in_(("prepare_reservation", "prepare_booking_option")),
                )
                .with_for_update()
            )
            if pending is None:
                raise AppError(
                    404,
                    "pending_action_not_found",
                    "Pending reservation action not found",
                )
            if pending.status == "executed":
                return ToolOutcome(
                    action_id=pending.action_id,
                    tool=tool_name,
                    status="replayed",
                    summary={**pending.result_summary, "replayed": True},
                    validated_payload=pending.validated_payload_json,
                    payload_hash=pending.payload_hash,
                    existing_action_row=pending,
                )
            if pending.status != "pending_confirmation":
                raise AppError(
                    409,
                    "invalid_action_state",
                    f"Reservation action cannot be confirmed from '{pending.status}'",
                )

            vp = pending.validated_payload_json
            if pending.tool == "prepare_booking_option":
                group, was_replayed = create_group_reservation(
                    session, slug=actor.hotel_slug, payload=GroupReservationCreate.model_validate(vp),
                    idempotency_key=pending.action_id,
                )
                result_summary = {
                    "booking_group_id": str(group.id), "booking_reference": group.booking_reference,
                    "rooms": [room.room_number for room in group.rooms], "estimated_total_paise": group.total_paise,
                    "status": "confirmed", "replayed": was_replayed,
                }
            else:
                created_res, was_replayed = create_public_reservation(
                    session, slug=actor.hotel_slug, payload=PublicReservationCreate.model_validate(vp),
                    idempotency_key=pending.action_id,
                )
                result_summary = {
                    "reservation_id": str(created_res.id), "booking_reference": created_res.booking_reference,
                    "room_number": created_res.room_number, "status": created_res.status,
                    "estimated_total_paise": created_res.estimated_total_paise, "replayed": was_replayed,
                }
            pending.status = "executed"
            pending.result_summary = result_summary
            sanitized_vp = dict(pending.validated_payload_json)
            for k in ("guest_email", "guest_phone"):
                if sanitized_vp.get(k):
                    sanitized_vp[k] = "[REDACTED]"
            pending.validated_payload_json = sanitized_vp
            session.flush()
            return ToolOutcome(
                action_id=pending.action_id,
                tool=tool_name,
                status="replayed" if was_replayed else "executed",
                summary=result_summary,
                validated_payload=pending.validated_payload_json,
                payload_hash=pending.payload_hash,
                existing_action_row=pending,
            )

    except AppError as exc:
        return ToolOutcome(
            action_id=action_id,
            tool=tool_name,
            status="failed",
            summary={"code": exc.code, "message": exc.message},
            validated_payload=parsed_dict,
            payload_hash=p_hash,
        )

    return ToolOutcome(
        action_id=action_id,
        tool=tool_name,
        status="failed",
        summary={"code": "unhandled_tool", "message": f"Unsupported tool '{tool_name}'"},
        validated_payload=parsed_dict,
        payload_hash=p_hash,
    )
