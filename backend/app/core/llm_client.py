"""Shared OpenAI-compatible / Groq HTTP client with free-tier rate/token/retry protection."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import AppError
from app.core.request_timing import record_timing, time_phase

_CHAT_HTTP_CLIENT = httpx.Client(limits=httpx.Limits(max_connections=12, max_keepalive_connections=4))


@dataclass
class FreeTierBudgetState:
    requests_made: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    rate_limit_429_count: int = 0
    retries_used: int = 0
    quota_exhausted: bool = False
    last_request_monotonic: float = 0.0
    last_remaining_requests: int | None = None
    last_remaining_tokens: int | None = None


class FreeTierQuotaTracker:
    """Thread-safe tracker enforcing request budgets, token budgets, and gentle pacing."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.state = FreeTierBudgetState()

    def reset(self) -> None:
        with self._lock:
            self.state = FreeTierBudgetState()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            s = self.state
            return {
                "requests_made": s.requests_made,
                "prompt_tokens": s.prompt_tokens,
                "completion_tokens": s.completion_tokens,
                "total_tokens": s.total_tokens,
                "rate_limit_429_count": s.rate_limit_429_count,
                "retries_used": s.retries_used,
                "quota_exhausted": s.quota_exhausted,
                "last_remaining_requests": s.last_remaining_requests,
                "last_remaining_tokens": s.last_remaining_tokens,
            }

    def acquire_slot(self, settings: Settings) -> None:
        with self._lock:
            s = self.state
            if s.quota_exhausted:
                raise AppError(
                    429,
                    "llm_quota_exhausted",
                    "Free-tier LLM quota is exhausted; stopping without paid fallback.",
                )
            if s.requests_made >= settings.llm_session_request_budget:
                s.quota_exhausted = True
                raise AppError(
                    429,
                    "llm_budget_exceeded",
                    "Configured LLM session request budget reached; no paid fallback enabled.",
                )
            if s.total_tokens >= settings.llm_session_token_budget:
                s.quota_exhausted = True
                raise AppError(
                    429,
                    "llm_token_budget_exceeded",
                    "Configured LLM session token budget reached; no paid fallback enabled.",
                )
            wait_needed = (
                settings.llm_min_request_interval_seconds
                - (time.monotonic() - s.last_request_monotonic)
            )
            if s.last_request_monotonic > 0 and wait_needed > 0:
                time.sleep(min(wait_needed, settings.llm_max_retry_wait_seconds))
            s.last_request_monotonic = time.monotonic()
            s.requests_made += 1

    def record_headers_and_usage(
        self,
        headers: httpx.Headers | dict[str, str],
        usage: dict[str, Any] | None = None,
    ) -> None:
        with self._lock:
            s = self.state
            lower_hdrs = {str(k).lower(): str(v) for k, v in headers.items()}
            if "x-ratelimit-remaining-requests" in lower_hdrs:
                try:
                    rem_req = int(lower_hdrs["x-ratelimit-remaining-requests"])
                    s.last_remaining_requests = rem_req
                    if rem_req <= 0:
                        s.quota_exhausted = True
                except ValueError:
                    pass
            if "x-ratelimit-remaining-tokens" in lower_hdrs:
                try:
                    s.last_remaining_tokens = int(
                        lower_hdrs["x-ratelimit-remaining-tokens"]
                    )
                except ValueError:
                    pass
            if usage:
                pt = int(usage.get("prompt_tokens", 0) or 0)
                ct = int(usage.get("completion_tokens", 0) or 0)
                tt = int(usage.get("total_tokens", pt + ct) or 0)
                s.prompt_tokens += pt
                s.completion_tokens += ct
                s.total_tokens += tt

    def record_429(self, *, exhausted: bool = False) -> None:
        with self._lock:
            self.state.rate_limit_429_count += 1
            if exhausted:
                self.state.quota_exhausted = True

    def record_retry(self) -> None:
        with self._lock:
            self.state.retries_used += 1


_DEFAULT_TRACKER = FreeTierQuotaTracker()


def get_free_tier_tracker() -> FreeTierQuotaTracker:
    return _DEFAULT_TRACKER


def _parse_retry_after_seconds(headers: httpx.Headers | dict[str, str]) -> float | None:
    lower_hdrs = {str(k).lower(): str(v) for k, v in headers.items()}
    raw = lower_hdrs.get("retry-after")
    if raw:
        try:
            return max(0.0, float(raw))
        except ValueError:
            pass
    reset_tok = lower_hdrs.get("x-ratelimit-reset-tokens", "")
    # Groq returns reset durations like "1.845s" or "1m26.4s"
    if reset_tok.endswith("s") and "m" not in reset_tok and "h" not in reset_tok:
        try:
            return max(0.0, float(reset_tok[:-1]))
        except ValueError:
            pass
    return None


@dataclass(frozen=True)
class ChatCompletionResult:
    content: str
    parsed_json: dict[str, Any]
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


def call_openai_compatible_chat(
    *,
    settings: Settings,
    messages: list[dict[str, str]],
    model: str | None = None,
    max_completion_tokens: int | None = None,
    timeout_seconds: float | None = None,
    tracker: FreeTierQuotaTracker | None = None,
    http_post=None,
) -> ChatCompletionResult:
    """Invoke Groq / OpenAI-compatible JSON chat completion with free-tier safeguards."""
    api_key = settings.effective_llm_api_key
    if not api_key:
        raise AppError(
            503,
            "llm_provider_unconfigured",
            "LLM_API (or RAG_API_KEY) must be configured for live LLM inference.",
        )

    active_tracker = tracker or _DEFAULT_TRACKER
    target_model = (model or settings.effective_llm_model).strip()
    base_url = settings.effective_llm_base_url
    max_tokens = min(
        max_completion_tokens or settings.llm_max_completion_tokens,
        settings.llm_max_completion_tokens,
    )
    timeout = timeout_seconds or settings.llm_request_timeout_seconds
    post_fn = http_post or _CHAT_HTTP_CLIENT.post

    payload: dict[str, Any] = {
        "model": target_model,
        "temperature": 0,
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": messages,
    }
    if target_model.startswith("openai/gpt-oss"):
        payload["reasoning_effort"] = settings.llm_reasoning_effort

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    last_exc: AppError | None = None
    for attempt in range(settings.llm_max_retries + 1):
        active_tracker.acquire_slot(settings)
        try:
            record_timing("llm_calls", 1)
            with time_phase("llm_http_ms"):
                resp = post_fn(
                    f"{base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                    timeout=timeout,
                )
        except httpx.TimeoutException as exc:
            last_exc = AppError(504, "llm_timeout", "Live LLM request timed out")
            if attempt < settings.llm_max_retries:
                active_tracker.record_retry()
                wait_s = min(
                    settings.llm_backoff_base_seconds * (2**attempt),
                    settings.llm_max_retry_wait_seconds,
                )
                time.sleep(wait_s)
                continue
            raise last_exc from exc
        except httpx.HTTPError as exc:
            last_exc = AppError(502, "llm_transport_error", "Live LLM transport failed")
            if attempt < settings.llm_max_retries:
                active_tracker.record_retry()
                wait_s = min(
                    settings.llm_backoff_base_seconds * (2**attempt),
                    settings.llm_max_retry_wait_seconds,
                )
                time.sleep(wait_s)
                continue
            raise last_exc from exc

        active_tracker.record_headers_and_usage(resp.headers)

        if resp.status_code == 429:
            retry_after = _parse_retry_after_seconds(resp.headers)
            body_text = ""
            try:
                body_text = resp.text.lower()
            except Exception:
                pass
            daily_exhausted = "per day" in body_text or "rpd" in body_text
            if daily_exhausted or attempt >= settings.llm_max_retries:
                active_tracker.record_429(exhausted=daily_exhausted)
                raise AppError(
                    429,
                    "llm_quota_exhausted",
                    "LLM free-tier rate limit or daily quota reached; retry later.",
                )
            active_tracker.record_429(exhausted=False)
            active_tracker.record_retry()
            backoff_s = settings.llm_backoff_base_seconds * (2**attempt)
            wait_s = min(
                max(retry_after or 0.0, backoff_s),
                settings.llm_max_retry_wait_seconds,
            )
            time.sleep(wait_s)
            continue

        if resp.status_code in (502, 503, 504):
            if attempt < settings.llm_max_retries:
                active_tracker.record_retry()
                wait_s = min(
                    settings.llm_backoff_base_seconds * (2**attempt),
                    settings.llm_max_retry_wait_seconds,
                )
                time.sleep(wait_s)
                continue
            raise AppError(
                502, "llm_provider_error", f"LLM upstream returned {resp.status_code}"
            )

        if resp.status_code >= 400:
            raise AppError(
                502,
                "llm_provider_error",
                f"LLM provider rejected request with HTTP {resp.status_code}",
            )

        data = resp.json()
        usage = data.get("usage", {})
        completion_time = usage.get("completion_time")
        if isinstance(completion_time, (int, float)) and completion_time >= 0:
            record_timing("llm_provider_completion_ms", completion_time * 1000)
        active_tracker.record_headers_and_usage({}, usage=usage)
        content = str(data["choices"][0]["message"].get("content") or "").strip()
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise AppError(
                502, "llm_invalid_json", "LLM response was not valid JSON"
            ) from exc
        if not isinstance(parsed, dict):
            raise AppError(502, "llm_invalid_json", "LLM JSON response must be an object")

        return ChatCompletionResult(
            content=content,
            parsed_json=parsed,
            model=str(data.get("model") or target_model),
            prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
            completion_tokens=int(usage.get("completion_tokens", 0) or 0),
            total_tokens=int(usage.get("total_tokens", 0) or 0),
        )

    raise last_exc or AppError(502, "llm_provider_error", "LLM request failed")
