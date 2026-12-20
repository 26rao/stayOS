from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.modules.operations.schemas import (
    PriorityLiteral,
    ServiceCategoryLiteral,
)

ActorScopeLiteral = Literal["guest", "public_booking"]

GUEST_ALLOWED_TOOLS = frozenset(
    {
        "search_policy",
        "get_menu",
        "get_order_status",
        "create_service_request",
        "prepare_food_order",
        "confirm_food_order",
    }
)

PUBLIC_BOOKING_ALLOWED_TOOLS = frozenset(
    {
        "search_policy",
        "check_availability",
        "search_booking_options",
        "prepare_booking_option",
        "prepare_reservation",
        "confirm_reservation",
    }
)


# ---------------------------------------------------------------------------
# Strict Pydantic Tool Schemas (no model-controlled hotel_id / stay_id / SQL)
# ---------------------------------------------------------------------------


class SearchPolicyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=5, ge=1, le=10)


class GetMenuArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available_only: bool = True


class GetOrderStatusArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit: int = Field(default=10, ge=1, le=25)


class CreateServiceRequestArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: ServiceCategoryLiteral
    description: str = Field(min_length=2, max_length=500)
    priority: PriorityLiteral = "normal"


class PrepareFoodOrderItemArg(BaseModel):
    model_config = ConfigDict(extra="forbid")

    menu_item_id: uuid.UUID | None = None
    item_name: str | None = Field(default=None, min_length=1, max_length=120)
    quantity: int = Field(ge=1, le=20)

    @model_validator(mode="after")
    def _require_identifier(self) -> "PrepareFoodOrderItemArg":
        if self.menu_item_id is None and not (self.item_name or "").strip():
            raise ValueError("Either menu_item_id or item_name is required")
        return self


class PrepareFoodOrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[PrepareFoodOrderItemArg] = Field(min_length=1, max_length=20)


class ConfirmFoodOrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=3, max_length=128)


class CheckAvailabilityArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    arrival_date: date
    departure_date: date
    guests: int = Field(default=1, ge=1, le=20)

    @model_validator(mode="after")
    def _validate_range(self) -> "CheckAvailabilityArgs":
        if self.departure_date <= self.arrival_date:
            raise ValueError("departure_date must be after arrival_date")
        return self


class PrepareReservationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    room_id: uuid.UUID | None = None
    room_number: str | None = Field(default=None, min_length=1, max_length=20)
    arrival_date: date
    departure_date: date
    guests: int = Field(default=1, ge=1, le=10)
    guest_name: str = Field(min_length=1, max_length=120)
    guest_email: str | None = Field(default=None, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def _validate(self) -> "PrepareReservationArgs":
        if self.departure_date <= self.arrival_date:
            raise ValueError("departure_date must be after arrival_date")
        if self.room_id is None and not (self.room_number or "").strip():
            raise ValueError("Either room_id or room_number is required")
        return self


class ConfirmReservationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action_id: str = Field(min_length=3, max_length=128)


class SearchBookingOptionsArgs(CheckAvailabilityArgs):
    kind: Literal["group", "extra_bed", "flexible", "split"] | None = None


class PrepareBookingOptionArgs(SearchBookingOptionsArgs):
    option_number: int = Field(ge=1, le=8)
    guest_name: str = Field(min_length=1, max_length=120)
    guest_email: str | None = Field(default=None, max_length=255)
    guest_phone: str | None = Field(default=None, max_length=32)


TOOL_ARG_MODELS: dict[str, type[BaseModel]] = {
    "search_policy": SearchPolicyArgs,
    "get_menu": GetMenuArgs,
    "get_order_status": GetOrderStatusArgs,
    "create_service_request": CreateServiceRequestArgs,
    "prepare_food_order": PrepareFoodOrderArgs,
    "confirm_food_order": ConfirmFoodOrderArgs,
    "check_availability": CheckAvailabilityArgs,
    "search_booking_options": SearchBookingOptionsArgs,
    "prepare_booking_option": PrepareBookingOptionArgs,
    "prepare_reservation": PrepareReservationArgs,
    "confirm_reservation": ConfirmReservationArgs,
}


# ---------------------------------------------------------------------------
# HTTP API Request / Response Schemas
# ---------------------------------------------------------------------------


class AssistantMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: uuid.UUID | None = None
    confirm_action_id: str | None = Field(default=None, max_length=128)
    idempotency_key: str | None = Field(default=None, max_length=128)
    prior_user_turns: list[Annotated[str, Field(max_length=1000)]] = Field(default_factory=list, max_length=4)


class PendingActionOut(BaseModel):
    action_id: str
    tool: str
    summary: str
    total_paise: int | None = None
    currency: str = "INR"
    expires_note: str = "Requires explicit confirmation"


class ToolExecutionOut(BaseModel):
    action_id: str
    tool: str
    status: str
    summary: dict[str, Any]


class AssistantMessageResponse(BaseModel):
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    actor_scope: ActorScopeLiteral
    status: str
    reply: str
    clarifying_questions: list[str]
    pending_actions: list[PendingActionOut]
    tool_results: list[ToolExecutionOut]
    model: str
    latency_ms: int
    tool_calls_used: int
    timings: dict[str, float] = Field(default_factory=dict)
    source_url: str | None = None


class AgentActionTraceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action_id: str
    tool: str
    status: str
    result_summary: dict[str, Any]
    created_at: datetime


class AgentRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    hotel_id: uuid.UUID
    conversation_id: uuid.UUID
    actor_scope: str
    stay_id: uuid.UUID | None = None
    status: str
    model: str
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    user_message_redacted: str
    assistant_reply: str
    trace_json: list[dict[str, Any]]
    actions: list[AgentActionTraceOut]
    created_at: datetime


class AgentRunListResponse(BaseModel):
    items: list[AgentRunOut]
    total: int
    limit: int
    offset: int
