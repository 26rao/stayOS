from __future__ import annotations

from collections import defaultdict
from datetime import date
from typing import Iterable, TypeAlias

from app.modules.hotels.models import RoomType

BedHold: TypeAlias = tuple[date, date, int]


def room_extra_bed_limit(category: RoomType) -> int:
    maximum = category.maximum_occupancy or category.capacity
    return min(category.extra_bed_limit, maximum - category.capacity)


def peak_beds(holds: Iterable[BedHold], start: date, end: date) -> int:
    """Peak shared inventory use over a half-open date range."""
    changes = defaultdict(int)
    for arrival, departure, count in holds:
        if arrival < end and departure > start and count:
            changes[max(start, arrival)] += count
            changes[min(end, departure)] -= count
    current = peak = 0
    for day in sorted(changes):
        current += changes[day]
        peak = max(peak, current)
    return peak
