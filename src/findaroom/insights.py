"""Shared pieces of the forecasts: time-of-day bands, the "book by" rule, advice wording.

The forecasting itself lives in ``forecast`` (model, backtest) and ``rollup``
(turning raw slots into the statistics it reads).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

BANDS = {  # local start hour ranges
    "morning": (6, 12),
    "afternoon": (12, 17),
    "evening": (17, 22),
    "night": (22, 30),  # 22:00-06:00
}


def band_of(hour: int) -> str:
    for name, (lo, hi) in BANDS.items():
        if lo <= hour < hi or lo <= hour + 24 < hi:
            return name
    return "night"


@dataclass
class CurvePoint:
    hours: int
    free_share: float | None  # None when there isn't enough data
    sample: int


def book_by(curve: list[CurvePoint]) -> int | None:
    """Longest lead time at which over half the slots are still free.

    0 means "fine on the day"; None means not enough data to say.
    If even the earliest lead we have data for is under 50%, returns -1:
    "book as soon as it opens".
    """
    known = [p for p in curve if p.free_share is not None]
    if not known:
        return None
    # The curve rises with lead time. Walk down from the longest lead and stop at
    # the first dip to 50% or below, so one noisy point near the start can't
    # make the answer look rosier than it is.
    safe = None
    for p in sorted(known, key=lambda p: -p.hours):
        if p.free_share <= 0.5:
            break
        safe = p.hours
    return -1 if safe is None else safe


def advice_text(hours: int | None) -> str:
    if hours is None:
        return "Not enough data yet"
    if hours == -1:
        return "Book as soon as slots open"
    if hours == 0:
        return "Usually free on the day"
    # Never round down: telling someone a day is enough when it takes 30 hours
    # sends them to book too late.
    if hours % 24 == 0:
        days = hours // 24
        return f"Book at least {days} day{'s' if days != 1 else ''} ahead"
    if hours < 48:
        return f"Book at least {hours} hour{'s' if hours != 1 else ''} ahead"
    return f"Book at least {math.ceil(hours / 24)} days ahead"
