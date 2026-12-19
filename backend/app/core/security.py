from __future__ import annotations

import hmac
import logging
import re
import threading
import time
from urllib.parse import urlparse

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.core.config import Settings, get_settings
from app.core.connections import build_redis_client
from app.core.errors import error_payload, get_request_id
from app.modules.stays.dependencies import GUEST_SESSION_COOKIE_NAME

CSRF_COOKIE_NAME = "stayos_csrf_token"
CSRF_HEADER_NAME = "X-CSRF-Token"

_MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_CSRF_EXEMPT_PREFIXES = (
    "/api/v1/guest/session/exchange",
    "/api/v1/webhooks/",
    "/api/v1/internal/qstash/",
)
_AI_PATH_PATTERNS = (
    re.compile(r"^/api/v1/guest/assistant/"),
    re.compile(r"^/api/v1/public/[^/]+/assistant/"),
    re.compile(r"^/api/v1/guest/knowledge/"),
    re.compile(r"^/api/v1/hotels/[^/]+/knowledge/query$"),
)

_access_logger = logging.getLogger("stayos.access")


def classify_rate_limit_bucket(path: str, settings: Settings) -> tuple[str, int] | None:
    if any(p.match(path) for p in _AI_PATH_PATTERNS):
        return "ai", settings.rate_limit_ai_per_minute
    if path in ("/api/v1/guest/session/exchange", "/api/v1/guest/realtime-ticket", "/api/v1/me"):
        return "auth", settings.rate_limit_auth_per_minute
    if path.startswith("/api/v1/public/"):
        return "public", settings.rate_limit_public_per_minute
    return None


class SlidingWindowRateLimiter:
    """Per-bucket minute rate limiter backed by Redis with safe in-memory fallback."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._memory_buckets: dict[str, tuple[int, int]] = {}
        self._redis = None
        self._redis_url: str = ""

    def reset(self, redis_url: str = "") -> None:
        with self._lock:
            self._memory_buckets.clear()
        client = self._get_redis(redis_url)
        if client is not None:
            try:
                keys = list(client.scan_iter("rl:*", count=100))
                if keys:
                    client.delete(*keys)
            except Exception:
                pass

    def _get_redis(self, redis_url: str):
        if not redis_url:
            return None
        with self._lock:
            if self._redis is None or self._redis_url != redis_url:
                self._redis = build_redis_client(redis_url)
                self._redis_url = redis_url
            return self._redis

    def check_and_increment(
        self,
        *,
        bucket: str,
        client_key: str,
        limit: int,
        redis_url: str = "",
        window_seconds: int = 60,
    ) -> tuple[bool, int]:
        now_window = int(time.time() // window_seconds)
        retry_after = max(1, window_seconds - int(time.time() % window_seconds))
        key = f"rl:{bucket}:{client_key}:{now_window}"

        client = self._get_redis(redis_url)
        if client is not None:
            try:
                count = int(client.incr(key))
                if count == 1:
                    client.expire(key, window_seconds + 5)
                return (count <= limit, retry_after)
            except Exception:
                # Fall back to process-local limiter if transient Redis hiccup occurs
                pass

        with self._lock:
            stored = self._memory_buckets.get(key)
            if stored is None or stored[0] != now_window:
                count = 1
            else:
                count = stored[1] + 1
            self._memory_buckets[key] = (now_window, count)
            # Prune expired windows to prevent unbounded growth
            if len(self._memory_buckets) > 2048:
                self._memory_buckets = {
                    k: v
                    for k, v in self._memory_buckets.items()
                    if v[0] >= now_window - 1
                }
            return (count <= limit, retry_after)


_RATE_LIMITER = SlidingWindowRateLimiter()


def reset_rate_limiter(redis_url: str = "") -> None:
    _RATE_LIMITER.reset(redis_url=redis_url)


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("X-Forwarded-For", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    return (request.client.host if request.client else "unknown")[:64]


def _allowed_origin(origin_or_referer: str, settings: Settings) -> bool:
    parsed = urlparse(origin_or_referer.strip())
    if not parsed.scheme or not parsed.netloc:
        return False
    candidate = f"{parsed.scheme}://{parsed.netloc}".lower()
    allowed = {o.lower() for o in settings.effective_cors_origins}
    if settings.frontend_base_url:
        allowed.add(settings.frontend_base_url.strip().rstrip("/").lower())
    return candidate in allowed


def register_security_middleware(app: FastAPI) -> None:
    @app.middleware("http")
    async def security_hardening_middleware(request: Request, call_next):
        start_t = time.perf_counter()
        settings = get_settings()
        path = request.url.path
        method = request.method.upper()
        rid = get_request_id(request)

        # 1. Request payload size limit
        content_len_raw = request.headers.get("Content-Length")
        if content_len_raw:
            try:
                if int(content_len_raw) > settings.max_request_body_bytes:
                    return JSONResponse(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        content=error_payload(
                            "payload_too_large",
                            f"Request exceeds max size of {settings.max_request_body_bytes} bytes",
                            rid,
                        ),
                    )
            except ValueError:
                pass

        # 2. CSRF protection on cookie-authenticated mutations
        if (
            method in _MUTATING_METHODS
            and not any(path.startswith(p) for p in _CSRF_EXEMPT_PREFIXES)
        ):
            has_guest_cookie = bool(request.cookies.get(GUEST_SESSION_COOKIE_NAME))
            has_bearer = request.headers.get("Authorization", "").lower().startswith("bearer ")
            if has_guest_cookie and not has_bearer:
                origin_hdr = request.headers.get("Origin") or request.headers.get("Referer")
                if origin_hdr and not _allowed_origin(origin_hdr, settings):
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content=error_payload(
                            "csrf_invalid_origin",
                            "Cross-site request origin is not permitted",
                            rid,
                        ),
                    )
                csrf_cookie = request.cookies.get(CSRF_COOKIE_NAME, "")
                csrf_header = request.headers.get(CSRF_HEADER_NAME, "")
                if (
                    not csrf_cookie
                    or not csrf_header
                    or not hmac.compare_digest(csrf_cookie, csrf_header)
                ):
                    return JSONResponse(
                        status_code=status.HTTP_403_FORBIDDEN,
                        content=error_payload(
                            "csrf_invalid",
                            "Missing or invalid CSRF token for cookie-authenticated mutation",
                            rid,
                        ),
                    )

        # 3. Rate limiting on public, auth, and AI endpoints
        if settings.rate_limit_enabled:
            bucket_spec = classify_rate_limit_bucket(path, settings)
            if bucket_spec is not None:
                bucket, limit = bucket_spec
                allowed, retry_after = _RATE_LIMITER.check_and_increment(
                    bucket=bucket,
                    client_key=_client_ip(request),
                    limit=limit,
                    redis_url=settings.normalized_redis_url,
                )
                if not allowed:
                    return JSONResponse(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        content=error_payload(
                            "rate_limit_exceeded",
                            f"Too many requests for {bucket} endpoint; please retry later",
                            rid,
                        ),
                        headers={"Retry-After": str(retry_after)},
                    )

        response = await call_next(request)

        # 4. Security headers & redacted structured access log
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if path.startswith("/api/v1/"):
            response.headers.setdefault("Cache-Control", "no-store")

        duration_ms = round((time.perf_counter() - start_t) * 1000.0, 2)
        _access_logger.info(
            "http_request",
            extra={
                "request_id": rid,
                "method": method,
                "path": path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response
