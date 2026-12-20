from __future__ import annotations

import time
import uuid
from typing import Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.llm_adapter import PlannedToolCall, PlannerOutput, get_agent_planner
from app.agents.tools import (
    AgentActorContext,
    ToolOutcome,
    execute_agent_tool,
    redact_pii,
)
from app.core.config import Settings


class ConciergeState(TypedDict):
    actor_scope: str
    hotel_id: str
    hotel_slug: str
    stay_id: str | None
    conversation_id: str
    user_message: str
    confirm_action_id: str | None
    client_action_id: str | None
    pending_confirm_tool: str | None
    menu_item_names: list[str]
    intents: list[str]
    planned_calls: list[dict[str, Any]]
    cursor: int
    tool_calls_used: int
    max_tool_calls: int
    deadline_monotonic: float
    timed_out: bool
    budget_exceeded: bool
    direct_refusal: str | None
    clarifying_questions: list[str]
    pending_actions: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    outcomes: list[ToolOutcome]
    assistant_reply: str
    status: str
    model_name: str
    prompt_tokens: int
    completion_tokens: int
    trace: list[dict[str, Any]]


def _format_outcome_line(o: ToolOutcome) -> str:
    if o.status in ("unauthorized", "invalid_argument", "failed"):
        msg = o.summary.get("message", o.status)
        return f"Could not complete {o.tool}: {msg}"

    if o.tool == "search_policy":
        ans = o.summary.get("answer", "")
        cites = o.summary.get("citations") or []
        if cites:
            ref_list = ", ".join(f"{c['title']} v{c['version']} p.{c['page']}" for c in cites[:2])
            return f"{ans} (Source: {ref_list})"
        return str(ans)

    if o.tool == "create_service_request":
        return (
            f"Created {o.summary.get('department')} request "
            f"(category: {o.summary.get('category')}, status: {o.summary.get('status')})."
        )

    if o.tool == "get_menu":
        items = o.summary.get("items") or []
        if not items:
            return "No menu items are currently available."
        preview = ", ".join(f"{i['name']} (₹{i['price_paise'] // 100})" for i in items[:6])
        return f"Available menu: {preview}."

    if o.tool == "get_order_status":
        orders = o.summary.get("orders") or []
        if not orders:
            return "You have no room-service orders for this stay yet."
        latest = orders[0]
        return f"Latest order is '{latest['status']}' ({', '.join(latest['items'])}, ₹{latest['total_paise'] // 100})."

    if o.tool == "prepare_food_order":
        return (
            f"Prepared order awaiting confirmation ({o.pending_summary_text}); "
            f"confirm with action_id '{o.action_id}'."
        )

    if o.tool == "confirm_food_order":
        tag = "already confirmed" if o.status == "replayed" else "placed"
        return f"Room-service order {tag} (status: {o.summary.get('status')}, ₹{o.summary.get('total_paise', 0) // 100})."

    if o.tool in ("check_availability", "search_booking_options"):
        rooms = o.summary.get("available_rooms") or []
        if not rooms:
            options = o.summary.get("options") or []
            if not options:
                return "No bookable options were found for those dates and guest count."
            labels = {"group": "multiple rooms", "extra_bed": "extra bed", "flexible": "nearby dates", "split": "one room change"}
            currency = o.summary.get("currency", "INR")
            return "\n".join(
                f"Option {index} ({labels[option['kind']]}), {option['arrival_date']} to {option['departure_date']}: "
                + ", ".join(f"{room['room_type_name']} {room['room_number']} for {room['guests']} guest(s)"
                            + (f" ({room['arrival_date']} to {room['departure_date']})" if option["kind"] == "split" else "")
                            for room in option["rooms"])
                + f". {currency} {option['total_paise'] / 100:.2f} total."
                for index, option in enumerate(options, 1)
            )
        top = ", ".join(
            f"Room {r['room_number']} ({r['room_type_name']}, est. ₹{r['estimated_total_paise'] // 100})"
            for r in rooms[:4]
        )
        return f"Available rooms ({o.summary.get('nights')} night(s)): {top}."

    if o.tool in ("prepare_reservation", "prepare_booking_option"):
        return (
            f"Prepared reservation awaiting confirmation ({o.pending_summary_text}). Use the confirmation control to book."
        )

    if o.tool == "confirm_reservation":
        tag = "already confirmed" if o.status == "replayed" else "confirmed"
        room_details = ", ".join(o.summary.get("rooms", [])) or str(o.summary.get("room_number"))
        return (
            f"Reservation {tag}! Reference: {o.summary.get('booking_reference')} "
            f"(Rooms: {room_details})."
        )

    return f"{o.tool}: {o.status}"


def run_concierge_graph(
    *,
    session: Session,
    actor: AgentActorContext,
    conversation_id: uuid.UUID,
    user_message: str,
    confirm_action_id: str | None,
    client_action_id: str | None,
    pending_confirm_tool: str | None,
    menu_item_names: list[str],
    settings: Settings,
    initial_plan: PlannerOutput | None = None,
) -> ConciergeState:
    planner = get_agent_planner(settings)

    def supervisor_node(state: ConciergeState) -> dict[str, Any]:
        plan_out = initial_plan or planner.plan(
            actor_scope=state["actor_scope"],
            user_message=state["user_message"],
            confirm_action_id=state["confirm_action_id"],
            pending_confirm_tool=state["pending_confirm_tool"],
            menu_item_names=state["menu_item_names"],
        )
        raw_calls = [
            {"domain": c.domain, "tool": c.tool, "args": c.args}
            for c in plan_out.planned_calls
        ]
        trace = list(state["trace"])
        trace.append(
            {
                "node": "supervisor",
                "intents": plan_out.intents,
                "planned_tools": [c["tool"] for c in raw_calls],
                "clarifying_count": len(plan_out.clarifying_questions),
            }
        )
        return {
            "intents": plan_out.intents,
            "planned_calls": raw_calls,
            "clarifying_questions": plan_out.clarifying_questions,
            "direct_refusal": plan_out.direct_refusal,
            "model_name": plan_out.model_name,
            "prompt_tokens": plan_out.prompt_tokens,
            "completion_tokens": plan_out.completion_tokens,
            "trace": trace,
        }

    def _run_specialist(domain_name: str, state: ConciergeState) -> dict[str, Any]:
        idx = state["cursor"]
        calls = state["planned_calls"]
        if idx >= len(calls):
            return {}

        if state["tool_calls_used"] >= state["max_tool_calls"]:
            trace = list(state["trace"])
            trace.append({"node": domain_name, "halted": "step_budget_exceeded"})
            return {"budget_exceeded": True, "cursor": len(calls), "trace": trace}

        if time.monotonic() >= state["deadline_monotonic"]:
            trace = list(state["trace"])
            trace.append({"node": domain_name, "halted": "timeout"})
            return {"timed_out": True, "cursor": len(calls), "trace": trace}

        call_spec = calls[idx]
        explicit_id = (
            state["client_action_id"]
            if len(calls) == 1 and state["client_action_id"]
            else (
                f"{state['client_action_id']}:{idx}"
                if state["client_action_id"]
                else None
            )
        )
        outcome = execute_agent_tool(
            session,
            actor=actor,
            tool_name=call_spec["tool"],
            raw_args=call_spec.get("args") or {},
            settings=settings,
            explicit_action_id=explicit_id,
            confirmation_action_id=confirm_action_id,
            conversation_id=conversation_id,
        )

        outcomes = [*state["outcomes"], outcome]
        tool_results = [
            *state["tool_results"],
            {
                "action_id": outcome.action_id,
                "tool": outcome.tool,
                "status": outcome.status,
                "summary": outcome.summary,
            },
        ]
        pending_actions = list(state["pending_actions"])
        if outcome.status == "pending_confirmation":
            pending_actions.append(
                {
                    "action_id": outcome.action_id,
                    "tool": outcome.tool,
                    "summary": outcome.pending_summary_text or outcome.tool,
                    "total_paise": outcome.pending_total_paise,
                    "currency": str(outcome.summary.get("currency", "INR")),
                }
            )

        trace = list(state["trace"])
        trace.append(
            {
                "node": f"{domain_name}_agent",
                "tool": outcome.tool,
                "action_id": outcome.action_id,
                "status": outcome.status,
                "summary": redact_pii(str(outcome.summary.get("code") or outcome.status)),
            }
        )
        return {
            "cursor": idx + 1,
            "tool_calls_used": state["tool_calls_used"] + 1,
            "outcomes": outcomes,
            "tool_results": tool_results,
            "pending_actions": pending_actions,
            "trace": trace,
        }

    def knowledge_node(state: ConciergeState) -> dict[str, Any]:
        return _run_specialist("knowledge", state)

    def operations_node(state: ConciergeState) -> dict[str, Any]:
        return _run_specialist("operations", state)

    def room_service_node(state: ConciergeState) -> dict[str, Any]:
        return _run_specialist("room_service", state)

    def booking_node(state: ConciergeState) -> dict[str, Any]:
        return _run_specialist("booking", state)

    def respond_node(state: ConciergeState) -> dict[str, Any]:
        if state["direct_refusal"]:
            return {"status": "completed", "assistant_reply": state["direct_refusal"]}

        outcomes = state["outcomes"]
        clarifications = state["clarifying_questions"]
        lines = [_format_outcome_line(o) for o in outcomes]
        if state["budget_exceeded"]:
            lines.append("Stopped remaining actions after reaching the 8-tool step budget.")
        if state["timed_out"]:
            lines.append("Stopped remaining actions because the assistant execution timed out.")
        lines.extend(clarifications)

        if not lines:
            lines.append("How can I assist you with your stay today?")

        ok_count = sum(
            1 for o in outcomes if o.status in ("executed", "replayed", "pending_confirmation")
        )
        err_count = sum(
            1 for o in outcomes if o.status in ("failed", "unauthorized", "invalid_argument")
        )

        if state["timed_out"]:
            final_status = "partial_success" if ok_count > 0 else "timed_out"
        elif state["budget_exceeded"] and ok_count > 0:
            final_status = "partial_success"
        elif err_count > 0 and ok_count > 0:
            final_status = "partial_success"
        elif err_count > 0 and ok_count == 0:
            final_status = "failed"
        elif state["pending_actions"]:
            final_status = "awaiting_confirmation"
        elif clarifications and ok_count == 0:
            final_status = "needs_clarification"
        else:
            final_status = "completed"

        return {"status": final_status, "assistant_reply": "\n".join(lines)}

    def route_next(
        state: ConciergeState,
    ) -> Literal["knowledge", "operations", "room_service", "booking", "respond"]:
        if state["direct_refusal"] or state["timed_out"] or state["budget_exceeded"]:
            return "respond"
        idx = state["cursor"]
        calls = state["planned_calls"]
        if idx >= len(calls):
            return "respond"
        domain = calls[idx].get("domain", "knowledge")
        if domain in ("knowledge", "operations", "room_service", "booking"):
            return domain  # type: ignore[return-value]
        return "knowledge"

    graph = StateGraph(ConciergeState)
    graph.add_node("supervisor", supervisor_node)
    graph.add_node("knowledge", knowledge_node)
    graph.add_node("operations", operations_node)
    graph.add_node("room_service", room_service_node)
    graph.add_node("booking", booking_node)
    graph.add_node("respond", respond_node)

    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges(
        "supervisor",
        route_next,
        {
            "knowledge": "knowledge",
            "operations": "operations",
            "room_service": "room_service",
            "booking": "booking",
            "respond": "respond",
        },
    )
    for worker in ("knowledge", "operations", "room_service", "booking"):
        graph.add_conditional_edges(
            worker,
            route_next,
            {
                "knowledge": "knowledge",
                "operations": "operations",
                "room_service": "room_service",
                "booking": "booking",
                "respond": "respond",
            },
        )
    graph.add_edge("respond", END)
    compiled = graph.compile()

    initial_state: ConciergeState = {
        "actor_scope": actor.scope,
        "hotel_id": str(actor.hotel_id),
        "hotel_slug": actor.hotel_slug,
        "stay_id": str(actor.stay_id) if actor.stay_id else None,
        "conversation_id": str(conversation_id),
        "user_message": user_message,
        "confirm_action_id": confirm_action_id,
        "client_action_id": client_action_id,
        "pending_confirm_tool": pending_confirm_tool,
        "menu_item_names": menu_item_names,
        "intents": [],
        "planned_calls": [],
        "cursor": 0,
        "tool_calls_used": 0,
        "max_tool_calls": settings.agent_max_tool_calls,
        "deadline_monotonic": time.monotonic() + settings.agent_timeout_seconds,
        "timed_out": False,
        "budget_exceeded": False,
        "direct_refusal": None,
        "clarifying_questions": [],
        "pending_actions": [],
        "tool_results": [],
        "outcomes": [],
        "assistant_reply": "",
        "status": "completed",
        "model_name": planner.model_name if hasattr(planner, "model_name") else "unknown",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "trace": [],
    }
    return compiled.invoke(initial_state)
