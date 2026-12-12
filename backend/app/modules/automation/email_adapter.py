from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SentEmail:
    recipient: str
    subject: str
    body: str


class EmailAdapter(Protocol):
    def send_email(self, *, recipient: str, subject: str, body: str) -> None: ...


@dataclass
class DevEmailAdapter:
    """Deterministic in-memory/logging email adapter for local dev and tests (never sends real email)."""

    sent: list[SentEmail] = field(default_factory=list)

    def send_email(self, *, recipient: str, subject: str, body: str) -> None:
        # Never log recipient PII or body contents in structured logs.
        logger.info("DevEmailAdapter recorded synthetic email template=%s", subject)
        self.sent.append(SentEmail(recipient=recipient, subject=subject, body=body))
