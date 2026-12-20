from __future__ import annotations

import re

from app.agents.llm_adapter import PlannedToolCall, PlannerOutput

_QR_QUESTIONS = {
    "how do i find my qr", "how do i find my qr code", "where is my qr code", "where is my room qr",
    "how do i get my room qr", "how do i access the guest portal", "how do i get a stay access code",
    "my stay access code is invalid", "my access code has already been used",
}
QR_REPLY = (
    "After check-in, reception provides the room QR or portal link and a fresh one-time stay access code. "
    "Scan the QR and enter the code to access guest services. If the code is invalid or already used, "
    "request a replacement from reception."
)
_POLICY_QUESTION = re.compile(
    r"(?:what time is breakfast served(?: at the banyan courtyard)?|what are the breakfast hours|"
    r"when is breakfast|what time is check[- ]in|what time is check[- ]?out|"
    r"what is (?:the|your) cancellation policy|is wi[- ]?fi available)"
)
_AVAILABILITY_QUESTION = re.compile(
    r"check availability from (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2}) for (\d{1,2}) guests?"
)


def public_booking_route(message: str) -> tuple[str | None, PlannerOutput | None]:
    normalized = " ".join(message.casefold().strip().rstrip("?.!").split())
    if normalized in _QR_QUESTIONS:
        return QR_REPLY, None
    if _POLICY_QUESTION.fullmatch(normalized):
        return None, PlannerOutput("deterministic-routing", ["policy"], [
            PlannedToolCall("knowledge", "search_policy", {"query": message}),
        ])
    match = _AVAILABILITY_QUESTION.fullmatch(normalized)
    if match:
        arrival, departure, guests = match.groups()
        return None, PlannerOutput("deterministic-routing", ["booking"], [
            PlannedToolCall("booking", "check_availability", {
                "arrival_date": arrival, "departure_date": departure, "guests": int(guests),
            }),
        ])
    return None, None
