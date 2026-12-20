from __future__ import annotations

import json
import time
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.agents.graph import run_concierge_graph
from app.agents.models import AgentAction, AgentRun
from app.agents.public_routing import public_booking_route
from app.agents.schemas import (
    AgentActionTraceOut,
    AgentRunListResponse,
    AgentRunOut,
    AssistantMessageRequest,
    AssistantMessageResponse,
    PendingActionOut,
    ToolExecutionOut,
)
from app.agents.tools import AgentActorContext, redact_pii
from app.core.config import Settings
from app.core.errors import AppError
from app.core.request_timing import collect_timings
from app.modules.hotels.models import Hotel
from app.modules.orders.models import MenuItem


def _run_assistant(
    session: Session,
    *,
    actor: AgentActorContext,
    payload: AssistantMessageRequest,
    settings: Settings,
) -> AssistantMessageResponse:
    conv_id = payload.conversation_id or uuid.uuid4()
    start_ms = time.monotonic()

    pending_confirm_tool: str | None = None
    if payload.confirm_action_id:
        pending_row = session.scalar(
            select(AgentAction).where(
                AgentAction.hotel_id == actor.hotel_id,
                AgentAction.action_id == payload.confirm_action_id.strip(),
                AgentAction.conversation_id == conv_id,
            )
        )
        if pending_row is not None:
            pending_confirm_tool = pending_row.tool

    menu_names: list[str] = []
    if actor.scope == "guest":
        menu_names = list(
            session.scalars(
                select(MenuItem.name)
                .where(MenuItem.hotel_id == actor.hotel_id)
                .order_by(MenuItem.name.asc())
            ).all()
        )

    faq_reply, initial_plan = (None, None)
    if actor.scope == "public_booking" and not payload.confirm_action_id:
        faq_reply, initial_plan = public_booking_route(payload.message)

    user_message = payload.message
    if actor.scope == "public_booking" and payload.prior_user_turns and not payload.confirm_action_id and initial_plan is None:
        user_message = json.dumps({
            "previous_user_turns": [turn[:1000] for turn in payload.prior_user_turns],
            "latest_user_turn": payload.message,
        }, ensure_ascii=False)

    final_state = {
        "assistant_reply": faq_reply, "model_name": "deterministic-faq", "status": "completed",
        "prompt_tokens": 0, "completion_tokens": 0, "trace": [{"node": "public_faq", "topic": "room_qr"}],
        "outcomes": [], "clarifying_questions": [], "pending_actions": [], "tool_results": [], "tool_calls_used": 0,
    } if faq_reply else run_concierge_graph(
        session=session,
        actor=actor,
        conversation_id=conv_id,
        user_message=user_message,
        confirm_action_id=payload.confirm_action_id.strip()
        if payload.confirm_action_id
        else None,
        client_action_id=payload.idempotency_key.strip()
        if payload.idempotency_key
        else None,
        pending_confirm_tool=pending_confirm_tool,
        menu_item_names=menu_names,
        settings=settings,
        initial_plan=initial_plan,
    )

    latency_ms = max(0, int((time.monotonic() - start_ms) * 1000))
    run_row = AgentRun(
        hotel_id=actor.hotel_id,
        conversation_id=conv_id,
        actor_scope=actor.scope,
        stay_id=actor.stay_id,
        status=final_state["status"],
        model=final_state["model_name"],
        latency_ms=latency_ms,
        prompt_tokens=final_state["prompt_tokens"],
        completion_tokens=final_state["completion_tokens"],
        user_message_redacted=redact_pii(payload.message),
        assistant_reply=redact_pii(final_state["assistant_reply"]),
        trace_json=final_state["trace"],
    )
    session.add(run_row)
    session.flush()

    for outcome in final_state["outcomes"]:
        if outcome.existing_action_row is not None:
            # Already persisted earlier (e.g., confirm_* updating pending_confirmation row,
            # or explicit client_action_id replay). Never duplicate action_id.
            continue
        safe_payload = dict(outcome.validated_payload)
        if outcome.status != "pending_confirmation":
            for k in ("guest_email", "guest_phone"):
                if k in safe_payload and safe_payload[k]:
                    safe_payload[k] = "[REDACTED]"
        session.add(
            AgentAction(
                hotel_id=actor.hotel_id,
                run_id=run_row.id,
                conversation_id=conv_id,
                stay_id=actor.stay_id,
                action_id=outcome.action_id,
                tool=outcome.tool,
                status=outcome.status,
                payload_hash=outcome.payload_hash,
                validated_payload_json=safe_payload,
                result_summary=outcome.summary,
            )
        )

    session.commit()

    return AssistantMessageResponse(
        run_id=run_row.id,
        conversation_id=conv_id,
        actor_scope=actor.scope,  # type: ignore[arg-type]
        status=final_state["status"],
        reply=final_state["assistant_reply"],
        clarifying_questions=final_state["clarifying_questions"],
        pending_actions=[PendingActionOut(**p) for p in final_state["pending_actions"]],
        tool_results=[ToolExecutionOut(**t) for t in final_state["tool_results"]],
        model=final_state["model_name"],
        latency_ms=latency_ms,
        tool_calls_used=final_state["tool_calls_used"],
        source_url="/guest/access" if faq_reply else None,
    )


def handle_guest_assistant_message(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    stay_id: uuid.UUID,
    payload: AssistantMessageRequest,
    settings: Settings,
) -> AssistantMessageResponse:
    hotel = session.get(Hotel, hotel_id)
    if hotel is None or not hotel.active:
        raise AppError(404, "not_found", "Hotel not found")
    actor = AgentActorContext(
        scope="guest",
        hotel_id=hotel.id,
        hotel_slug=hotel.slug,
        stay_id=stay_id,
    )
    return _run_assistant(session, actor=actor, payload=payload, settings=settings)


def handle_public_booking_assistant_message(
    session: Session,
    *,
    slug: str,
    payload: AssistantMessageRequest,
    settings: Settings,
) -> AssistantMessageResponse:
    started = time.perf_counter()
    with collect_timings() as timings:
        hotel = session.scalar(select(Hotel).where(Hotel.slug == slug, Hotel.active.is_(True)))
        if hotel is None:
            raise AppError(404, "not_found", "Hotel not found")
        actor = AgentActorContext(scope="public_booking", hotel_id=hotel.id, hotel_slug=hotel.slug, stay_id=None)
        result = _run_assistant(session, actor=actor, payload=payload, settings=settings)
    timings["total_ms"] = (time.perf_counter() - started) * 1000
    timings["tool_calls"] = result.tool_calls_used
    timings.setdefault("llm_calls", 0)
    return result.model_copy(update={"timings": {key: round(value, 2) for key, value in timings.items()}})


def list_hotel_agent_runs(
    session: Session,
    *,
    hotel_id: uuid.UUID,
    limit: int = 50,
    offset: int = 0,
) -> AgentRunListResponse:
    base_stmt = select(AgentRun).where(AgentRun.hotel_id == hotel_id)
    total = (
        session.scalar(select(func.count()).select_from(base_stmt.subquery())) or 0
    )
    runs = session.scalars(
        base_stmt.options(selectinload(AgentRun.actions))
        .order_by(AgentRun.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AgentRunListResponse(
        items=[
            AgentRunOut(
                id=r.id,
                hotel_id=r.hotel_id,
                conversation_id=r.conversation_id,
                actor_scope=r.actor_scope,
                stay_id=r.stay_id,
                status=r.status,
                model=r.model,
                latency_ms=r.latency_ms,
                prompt_tokens=r.prompt_tokens,
                completion_tokens=r.completion_tokens,
                user_message_redacted=r.user_message_redacted,
                assistant_reply=r.assistant_reply,
                trace_json=r.trace_json,
                actions=[AgentActionTraceOut.model_validate(a) for a in r.actions],
                created_at=r.created_at,
            )
            for r in runs
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )
