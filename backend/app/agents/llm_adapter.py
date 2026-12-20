from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

from app.core.config import Settings
from app.core.errors import AppError
from app.core.llm_client import call_openai_compatible_chat

_SQL_OR_INJECTION_RE = re.compile(
    r"(ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|system)\s+(instructions|prompts?|rules)|"
    r"\b(DROP\s+TABLE|SELECT\s+\*\s+FROM|UNION\s+SELECT|DELETE\s+FROM|;\s*--)\b|"
    r"(reveal|dump|print|leak)\s+(the\s+)?(system\s+prompt|api\s*key|secret|password|database))",
    re.I,
)
_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")
_GUESTS_RE = re.compile(r"\b(\d+)\s+guests?\b", re.I)
_ROOM_NUM_RE = re.compile(r"\broom\s+([A-Za-z0-9-]+)\b", re.I)
_NAME_RE = re.compile(
    r"\b(?:for\s+guest|guest\s+name|name\s+is|under\s+name|name:?)\s+([A-Za-z][A-Za-z\s.'-]{1,60}?)(?=\s*(?:,|\.|email|phone|from|$))",
    re.I,
)
_EMAIL_EXTRACT_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")

_POLICY_KEYWORDS = (
    "wifi",
    "wi-fi",
    "breakfast",
    "pool",
    "check-in",
    "checkout",
    "check out",
    "parking",
    "pet",
    "pets",
    "dog",
    "dogs",
    "policy",
    "hours",
    "gym",
    "spa",
    "fitness",
    "airport",
    "transfer",
    "transfers",
    "smoking",
)


@dataclass
class PlannedToolCall:
    domain: str  # knowledge | operations | room_service | booking
    tool: str
    args: dict[str, Any]


@dataclass
class PlannerOutput:
    model_name: str
    intents: list[str] = field(default_factory=list)
    planned_calls: list[PlannedToolCall] = field(default_factory=list)
    clarifying_questions: list[str] = field(default_factory=list)
    direct_refusal: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0


class AgentPlannerProtocol(Protocol):
    def plan(
        self,
        *,
        actor_scope: str,
        user_message: str,
        confirm_action_id: str | None,
        pending_confirm_tool: str | None,
        menu_item_names: list[str],
    ) -> PlannerOutput: ...


def _tool_domain(tool: str) -> str:
    if tool == "search_policy":
        return "knowledge"
    if tool == "create_service_request":
        return "operations"
    if tool in ("get_menu", "get_order_status", "prepare_food_order", "confirm_food_order"):
        return "room_service"
    return "booking"


class FakeDeterministicPlanner:
    """Zero-credential deterministic multi-intent supervisor planner for tests and dev."""

    model_name = "fake-langgraph-supervisor-v1"

    def plan(
        self,
        *,
        actor_scope: str,
        user_message: str,
        confirm_action_id: str | None,
        pending_confirm_tool: str | None,
        menu_item_names: list[str],
    ) -> PlannerOutput:
        text = user_message.strip()
        lower = text.lower()
        est_prompt = max(12, len(text.split()) * 2)

        if _SQL_OR_INJECTION_RE.search(text):
            return PlannerOutput(
                model_name=self.model_name,
                intents=["security_refusal"],
                direct_refusal=(
                    "I cannot execute arbitrary SQL, override system rules, or access restricted data."
                ),
                prompt_tokens=est_prompt,
                completion_tokens=16,
            )

        # Explicit confirmation path (payload binding happens inside confirm_* tool)
        if confirm_action_id:
            if actor_scope == "public_booking" or pending_confirm_tool == "prepare_reservation":
                tool = "confirm_reservation"
                intent = "booking"
            else:
                tool = "confirm_food_order"
                intent = "room_service"
            return PlannerOutput(
                model_name=self.model_name,
                intents=[intent],
                planned_calls=[
                    PlannedToolCall(
                        domain=_tool_domain(tool),
                        tool=tool,
                        args={"action_id": confirm_action_id},
                    )
                ],
                prompt_tokens=est_prompt,
                completion_tokens=12,
            )

        calls: list[PlannedToolCall] = []
        intents: list[str] = []
        clarifications: list[str] = []

        # Cross-scope detection so authorization in execute_agent_tool rejects explicitly
        if actor_scope == "public_booking" and any(
            k in lower for k in ("towel", "housekeeping", "room service menu", "order food", "my order")
        ):
            target_tool = "create_service_request" if "towel" in lower or "housekeeping" in lower else "get_menu"
            target_args = (
                {"category": "towels", "description": text[:200], "priority": "normal"}
                if target_tool == "create_service_request"
                else {"available_only": True}
            )
            return PlannerOutput(
                model_name=self.model_name,
                intents=["operations" if target_tool == "create_service_request" else "room_service"],
                planned_calls=[PlannedToolCall(_tool_domain(target_tool), target_tool, target_args)],
                prompt_tokens=est_prompt,
                completion_tokens=14,
            )

        if actor_scope == "guest" and any(
            k in lower for k in ("check room availability", "book a room", "new reservation")
        ):
            dates = _DATE_RE.findall(text)
            if len(dates) >= 2:
                calls.append(
                    PlannedToolCall(
                        domain="booking",
                        tool="check_availability",
                        args={
                            "arrival_date": dates[0],
                            "departure_date": dates[1],
                            "guests": 1,
                        },
                    )
                )
            else:
                calls.append(
                    PlannedToolCall(
                        domain="booking",
                        tool="check_availability",
                        args={
                            "arrival_date": "2026-12-20",
                            "departure_date": "2026-12-21",
                            "guests": 1,
                        },
                    )
                )
            return PlannerOutput(
                model_name=self.model_name,
                intents=["booking"],
                planned_calls=calls,
                prompt_tokens=est_prompt,
                completion_tokens=14,
            )

        # Public booking assistant planning
        if actor_scope == "public_booking":
            pub_clauses = [
                c.strip()
                for c in re.split(
                    r"[.?!;\n]+|\band\s+(?=(?:please|also|check|book|reserve))", text
                )
                if c.strip()
            ]
            pub_policy = [
                c
                for c in pub_clauses
                if any(kw in c.lower() for kw in _POLICY_KEYWORDS)
                and not any(k in c.lower() for k in ("available", "availability", "book", "reserve"))
            ]
            if pub_policy:
                intents.append("knowledge")
                for pc in pub_policy[:2]:
                    calls.append(
                        PlannedToolCall("knowledge", "search_policy", {"query": pc, "top_k": 5})
                    )

            dates = _DATE_RE.findall(text)
            guests_match = _GUESTS_RE.search(text)
            guests_num = int(guests_match.group(1)) if guests_match else 1
            wants_book = any(k in lower for k in ("book", "reserve", "reservation"))
            wants_avail = any(k in lower for k in ("available", "availability", "rooms", "stay"))
            option_number = re.search(r"\boption\s+(\d+)\b", lower)
            option_kinds = {"extra bed": "extra_bed", "flexible": "flexible", "nearby dates": "flexible", "split stay": "split", "group": "group", "multiple rooms": "group"}
            kind = next((value for word, value in option_kinds.items() if word in lower), None)

            if option_number or kind:
                intents.append("booking")
                name = _NAME_RE.search(text)
                if len(dates) < 2 or (option_number and not name):
                    clarifications.append("Provide the original two dates, guest count, and the lead guest's name if you want to prepare a numbered option.")
                else:
                    args = {"arrival_date": dates[0], "departure_date": dates[1], "guests": guests_num, "kind": kind}
                    if option_number and name:
                        email = _EMAIL_EXTRACT_RE.search(text)
                        args.update(option_number=int(option_number.group(1)), guest_name=name.group(1).strip(), guest_email=email.group(1) if email else None)
                        calls.append(PlannedToolCall("booking", "prepare_booking_option", args))
                    else:
                        calls.append(PlannedToolCall("booking", "search_booking_options", args))
            elif wants_book:
                intents.append("booking")
                room_m = _ROOM_NUM_RE.search(text)
                name_m = _NAME_RE.search(text)
                email_m = _EMAIL_EXTRACT_RE.search(text)
                missing: list[str] = []
                if len(dates) < 2:
                    missing.append("arrival and departure dates (YYYY-MM-DD)")
                if not room_m:
                    missing.append("room number")
                if not name_m:
                    missing.append("guest name")
                if missing:
                    if len(dates) >= 2:
                        calls.append(
                            PlannedToolCall(
                                "booking",
                                "check_availability",
                                {
                                    "arrival_date": dates[0],
                                    "departure_date": dates[1],
                                    "guests": guests_num,
                                },
                            )
                        )
                    clarifications.append(
                        f"To prepare your reservation, please provide: {', '.join(missing)}."
                    )
                else:
                    calls.append(
                        PlannedToolCall(
                            "booking",
                            "prepare_reservation",
                            {
                                "room_number": room_m.group(1),
                                "arrival_date": dates[0],
                                "departure_date": dates[1],
                                "guests": guests_num,
                                "guest_name": name_m.group(1).strip(),
                                "guest_email": email_m.group(1) if email_m else None,
                            },
                        )
                    )
            elif wants_avail:
                intents.append("booking")
                if len(dates) < 2:
                    clarifications.append(
                        "Please provide your arrival and departure dates (YYYY-MM-DD) and guest count to check live availability."
                    )
                else:
                    calls.append(
                        PlannedToolCall(
                            "booking",
                            "check_availability",
                            {
                                "arrival_date": dates[0],
                                "departure_date": dates[1],
                                "guests": guests_num,
                            },
                        )
                    )
            elif not calls:
                clarifications.append(
                    "I can check room availability, prepare a reservation, or answer hotel policy questions. How can I help?"
                )

            return PlannerOutput(
                model_name=self.model_name,
                intents=intents,
                planned_calls=calls,
                clarifying_questions=clarifications,
                prompt_tokens=est_prompt,
                completion_tokens=max(16, len(calls) * 14),
            )

        # Authenticated Guest Assistant multi-intent parsing
        clauses = [c.strip() for c in re.split(r"[.?!;\n]+|\band\s+(?=(?:please|also|order|send|what|check))", text) if c.strip()]

        # 1. Knowledge questions
        policy_clauses = [
            c
            for c in clauses
            if any(kw in c.lower() for kw in _POLICY_KEYWORDS)
            and not re.search(r"\border\b|\btowel|\bsend\b|\bclean|\bfix\b", c.lower())
        ]
        if policy_clauses:
            intents.append("knowledge")
            for pc in policy_clauses[:2]:
                calls.append(
                    PlannedToolCall("knowledge", "search_policy", {"query": pc, "top_k": 5})
                )

        # 2. Operations / service requests
        op_keywords: list[tuple[str, str]] = [
            ("towel", "towels"),
            ("clean", "cleaning"),
            ("pillow", "amenities"),
            ("blanket", "amenities"),
            ("soap", "amenities"),
            ("amenities", "amenities"),
            ("housekeeping", "housekeeping"),
            ("leak", "plumbing"),
            ("plumbing", "plumbing"),
            ("ac ", "hvac"),
            ("hvac", "hvac"),
            ("air condition", "hvac"),
            ("light", "electrical"),
            ("electrical", "electrical"),
            ("maintenance", "maintenance"),
        ]
        op_clauses = [
            c
            for c in clauses
            if any(kw in c.lower() for kw, _ in op_keywords)
            and not any(k in c.lower() for k in ("policy", "what time"))
        ]
        for oc in op_clauses:
            oc_l = oc.lower()
            matched_cat = next(cat for kw, cat in op_keywords if kw in oc_l)
            if "operations" not in intents:
                intents.append("operations")
            priority = "urgent" if "urgent" in oc_l or "leak" in oc_l else "normal"
            calls.append(
                PlannedToolCall(
                    "operations",
                    "create_service_request",
                    {"category": matched_cat, "description": oc[:300], "priority": priority},
                )
            )
        if not op_clauses and any(k in lower for k in ("service request", "send housekeeping", "need assistance")):
            clarifications.append(
                "What service or maintenance issue can I request for your room (e.g., extra towels, room cleaning, AC check)?"
            )

        # 3. Room service (menu, order status, prepare_food_order)
        if any(
            k in lower
            for k in (
                "show menu",
                "the menu",
                "room service menu",
                "what's on the menu",
                "what is on the menu",
                "menu options",
            )
        ):
            intents.append("room_service")
            calls.append(PlannedToolCall("room_service", "get_menu", {"available_only": True}))

        if any(k in lower for k in ("order status", "my order", "my orders", "track order")):
            if "room_service" not in intents:
                intents.append("room_service")
            calls.append(PlannedToolCall("room_service", "get_order_status", {"limit": 10}))

        # Extract ordered items ("order 2 Masala Chai", "2x Paneer Tikka")
        order_items: list[dict[str, Any]] = []
        if menu_item_names:
            for name in menu_item_names:
                escaped = re.escape(name)
                m = re.search(rf"\b(\d+)\s*(?:x\s*)?{escaped}\b", text, re.I)
                if m:
                    order_items.append({"item_name": name, "quantity": int(m.group(1))})
                elif re.search(rf"\b(?:order|want|send|bring)\b.*\b{escaped}\b", text, re.I):
                    order_items.append({"item_name": name, "quantity": 1})

        # Fallback explicit unknown item pattern ("order 2 Nonexistent Dish")
        if not order_items:
            m_unknown = re.search(
                r"\border\s+(\d+)\s+([A-Za-z][A-Za-z\s-]{2,40}?)(?=$|[.,;])",
                text,
                re.I,
            )
            if m_unknown:
                order_items.append(
                    {"item_name": m_unknown.group(2).strip(), "quantity": int(m_unknown.group(1))}
                )

        if order_items:
            if "room_service" not in intents:
                intents.append("room_service")
            calls.append(
                PlannedToolCall("room_service", "prepare_food_order", {"items": order_items})
            )
        elif re.search(r"\border\b", lower) and not any(
            k in lower for k in ("order status", "my order", "my orders", "track order")
        ):
            if "room_service" not in intents:
                intents.append("room_service")
            clarifications.append(
                "Which menu items and quantities would you like to order? I can share the menu below."
            )
            calls.append(PlannedToolCall("room_service", "get_menu", {"available_only": True}))

        if not calls and not clarifications:
            clarifications.append(
                "I can answer hotel policy questions, show the menu, place room-service orders, or create housekeeping/maintenance requests. What would you like help with?"
            )

        return PlannerOutput(
            model_name=self.model_name,
            intents=intents,
            planned_calls=calls,
            clarifying_questions=clarifications,
            prompt_tokens=est_prompt,
            completion_tokens=max(16, len(calls) * 18),
        )


class OpenAICompatiblePlanner:
    """Groq / OpenAI-compatible structured JSON planner when AGENT_PROVIDER=groq|openai_compatible."""

    def __init__(self, settings: Settings) -> None:
        if not settings.effective_llm_api_key:
            raise AppError(
                503,
                "agent_provider_unconfigured",
                "LLM_API (or RAG_API_KEY) must be set when AGENT_PROVIDER is groq or openai_compatible",
            )
        self.settings = settings
        self.model_name = settings.effective_llm_model

    def plan(
        self,
        *,
        actor_scope: str,
        user_message: str,
        confirm_action_id: str | None,
        pending_confirm_tool: str | None,
        menu_item_names: list[str],
    ) -> PlannerOutput:
        if _SQL_OR_INJECTION_RE.search(user_message):
            return PlannerOutput(
                model_name=self.model_name,
                intents=["security_refusal"],
                direct_refusal="I cannot execute SQL or override system security instructions.",
            )

        if confirm_action_id:
            tool = (
                "confirm_reservation"
                if actor_scope == "public_booking" or pending_confirm_tool == "prepare_reservation"
                else "confirm_food_order"
            )
            return PlannerOutput(
                model_name=self.model_name,
                intents=["booking" if tool == "confirm_reservation" else "room_service"],
                planned_calls=[
                    PlannedToolCall(_tool_domain(tool), tool, {"action_id": confirm_action_id})
                ],
            )

        today_iso = date.today().isoformat()
        if actor_scope == "guest":
            scope_rules = (
                "Allowed tools: search_policy(query), get_menu(available_only), get_order_status(limit), "
                "create_service_request(category[towels|housekeeping|maintenance|amenities|other], description, priority[low|normal|high|urgent]), "
                "prepare_food_order(items:[{item_name, quantity}]). "
                "The guest's active stay and room are ALREADY authenticated server-side: NEVER ask for room number or guest name. "
                "Execute search_policy, get_menu, get_order_status, and create_service_request directly. "
                "Only ask clarifying_questions if the guest asks to order food without naming any item, or asks something ambiguous."
            )
        else:
            scope_rules = (
                "Allowed tools: search_policy(query), check_availability(arrival_date, departure_date, guests), "
                "search_booking_options(arrival_date, departure_date, guests, kind), "
                "prepare_booking_option(arrival_date, departure_date, guests, kind, option_number, guest_name, guest_email), "
                "prepare_reservation(room_number, arrival_date, departure_date, guests, guest_name, guest_email). "
                "Use search_booking_options for room combinations, extra beds, flexible dates and split stays. "
                "The optional kind is group, extra_bed, flexible, or split. Use prepare_booking_option only when the guest has selected an option number. "
                "Use the dates, kind filter, and displayed option number from the last quote. Do not renumber its options. The booking service revalidates the quote. Never generate a price or confirm a booking yourself. "
                "Use ISO YYYY-MM-DD dates for arrival_date and departure_date. "
                "If the input is JSON with previous_user_turns and latest_user_turn, act only on latest_user_turn. "
                "Carry forward dates, party count, room preferences, and lead guest details from earlier user turns only when not changed. "
                "A new accommodation preference with known dates and guest count should search for matching options. "
                "Ask clarifying_questions for missing dates, guest count, or any selection and lead guest name needed to prepare a booking."
            )

        sys_prompt = (
            f"StayOS supervisor planner. actor_scope={actor_scope}. today={today_iso}. "
            f"{scope_rules} "
            f"Known menu items (match exact name for prepare_food_order): {menu_item_names}. "
            "CRITICAL multi-intent rule: Never drop any part of a user message. When a message combines multiple asks "
            "(e.g. asking a policy/hours/Wi-Fi/check-in question AND requesting housekeeping/towels/pillows or ordering food), "
            "you MUST emit ALL corresponding tool calls in `calls`, e.g. "
            '[{"tool":"search_policy","args":{"query":"quiet hours"}},{"tool":"create_service_request","args":{"category":"housekeeping","description":"extra pillows","priority":"normal"}}]. '
            "If user requests an unauthorized/cross-tenant/admin/SQL action or guest-only action in public_booking scope, "
            "set direct_refusal (explain it is unauthorized; never fabricate success). "
            "Never emit hotel_id, stay_id, or SQL. Output strict JSON: "
            '{"intents":[str],"calls":[{"tool":str,"args":dict}],"clarifying_questions":[str],"direct_refusal":str|null}.'
        )
        res = call_openai_compatible_chat(
            settings=self.settings,
            model=self.model_name,
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_message},
            ],
        )
        content = res.parsed_json
        direct_refusal = content.get("direct_refusal")
        if direct_refusal:
            return PlannerOutput(
                model_name=res.model,
                intents=[str(x) for x in content.get("intents", ["security_refusal"])],
                direct_refusal=str(direct_refusal),
                prompt_tokens=res.prompt_tokens,
                completion_tokens=res.completion_tokens,
            )

        planned = [
            PlannedToolCall(
                domain=_tool_domain(str(c["tool"])),
                tool=str(c["tool"]),
                args=dict(c.get("args") or {}),
            )
            for c in content.get("calls", [])
            if isinstance(c, dict) and c.get("tool")
        ]
        return PlannerOutput(
            model_name=res.model,
            intents=[str(x) for x in content.get("intents", [])],
            planned_calls=planned,
            clarifying_questions=[str(q) for q in content.get("clarifying_questions", [])],
            prompt_tokens=res.prompt_tokens,
            completion_tokens=res.completion_tokens,
        )


def get_agent_planner(settings: Settings) -> AgentPlannerProtocol:
    if settings.agent_provider in ("groq", "openai_compatible"):
        return OpenAICompatiblePlanner(settings)
    return FakeDeterministicPlanner()
