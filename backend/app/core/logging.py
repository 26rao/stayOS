from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from typing import Any

_BEARER_OR_JWT_RE = re.compile(
    r"(Bearer\s+[A-Za-z0-9._~+/=-]+|eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}(?:\.[A-Za-z0-9_-]+)?|\bgsk_[A-Za-z0-9]{20,}\b)",
    re.IGNORECASE,
)
_URI_CRED_RE = re.compile(r"(postgres(?:ql)?(?:\+psycopg)?://|rediss?://)([^\s:@/]+):([^\s@/]+)@", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r"((?:password|secret|api_key|token|credential)\s*[:=]\s*['\"]?)([^\s'\",}&]+)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{7,}\d)(?!\d)")
_REQUEST_UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", re.IGNORECASE)


def redact_sensitive_text(value: str) -> str:
    masked = _URI_CRED_RE.sub(r"\1[REDACTED]:[REDACTED]@", value)
    masked = _BEARER_OR_JWT_RE.sub("[REDACTED_TOKEN]", masked)
    masked = _SECRET_KV_RE.sub(r"\1[REDACTED]", masked)
    masked = _EMAIL_RE.sub("[EMAIL]", masked)
    masked = _PHONE_RE.sub("[PHONE]", masked)
    return masked


class RedactingJsonFormatter(logging.Formatter):
    """Structured single-line JSON log formatter with PII & credential redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_sensitive_text(record.getMessage()),
        }
        for attr in ("request_id", "method", "path", "status_code", "duration_ms"):
            val = getattr(record, attr, None)
            if val is not None:
                if isinstance(val, str) and not (attr == "request_id" and _REQUEST_UUID_RE.fullmatch(val)):
                    val = redact_sensitive_text(val)
                payload[attr] = val
        return json.dumps(payload, separators=(",", ":"))


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger("stayos")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(RedactingJsonFormatter())
        root.addHandler(handler)
    else:
        for h in root.handlers:
            h.setFormatter(RedactingJsonFormatter())
    root.propagate = False
