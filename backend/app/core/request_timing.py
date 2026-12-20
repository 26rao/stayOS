from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

from sqlalchemy import event
from sqlalchemy.engine import Engine

_active: ContextVar[dict[str, float] | None] = ContextVar("assistant_request_timing", default=None)


@contextmanager
def collect_timings() -> Iterator[dict[str, float]]:
    values: dict[str, float] = defaultdict(float)
    token = _active.set(values)
    try:
        yield values
    finally:
        _active.reset(token)


def record_timing(name: str, value: float) -> None:
    values = _active.get()
    if values is not None:
        values[name] += value


@contextmanager
def time_phase(name: str) -> Iterator[None]:
    start = perf_counter()
    try:
        yield
    finally:
        record_timing(name, (perf_counter() - start) * 1000)


@event.listens_for(Engine, "before_cursor_execute")
def start_database_timing(_conn, _cursor, _statement, _params, context, _many):
    if _active.get() is not None:
        context._stayos_query_started = perf_counter()


@event.listens_for(Engine, "after_cursor_execute")
def finish_database_timing(_conn, _cursor, _statement, _params, context, _many):
    start = getattr(context, "_stayos_query_started", None)
    if start is not None:
        record_timing("database_ms", (perf_counter() - start) * 1000)
