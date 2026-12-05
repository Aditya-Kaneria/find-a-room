"""Forecasts from the collector's history: how far ahead do spaces get booked?

The core measure is the **availability curve**: of the slots we watched, what
share was still free *h* hours before it started? It's computed only from
slots we were actually watching at that lead time, so a slot first seen 30
hours ahead says nothing about 72 hours ahead. That keeps early data honest.

From the curve:

* **Book-by lead:** the longest lead time at which most slots (>50%) are still
  free, e.g. "book at least 2 days ahead".
* **Busy heatmap:** share of slots booked by the time they start, per weekday
  and hour.
* **Release pattern:** how many days ahead new slots appear, and at what time of day.

Limitations:
* A booking's time is when we *observed* it, up to one collector interval
  (30 min) after it really happened. That's conservative: we never claim a room
  stays free longer than it did.
* Cancellations are ignored: a slot counts as booked from its first booking on.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from . import db
from .collect import LONDON

MIN_SAMPLE = 30  # slots needed at a lead time before reporting a number
LEAD_HOURS = list(range(0, 24, 1)) + list(range(24, 24 * 15, 6))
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


@dataclass(frozen=True)
class Observed:
    """One past slot, reduced to what the forecasts need (hours before start)."""

    location_id: int
    category_id: int
    start_local: datetime
    watched_from: float  # hours before start that we first saw it
    booked_lead: float | None  # hours before start that we first saw it booked
    first_seen_at: datetime


@dataclass
class CurvePoint:
    hours: int
    free_share: float | None  # None when fewer than MIN_SAMPLE slots
    sample: int


@dataclass
class Summary:
    location_id: int
    kind: str
    slots: int
    data_since: datetime | None
    booked_share: float | None  # share booked by start time
    book_by_hours: int | None  # longest lead with >50% still free (None: not enough data)
    advice: str
    by_band: dict[str, dict] = field(default_factory=dict)


def load_observed(
    conn: Connection,
    now: datetime,
    *,
    location_ids: list[int] | None = None,
    category_ids: list[int] | None = None,
    kind: str | None = "room",
    since: datetime | None = None,
) -> list[Observed]:
    """Past slots matching the filters (whose outcome is therefore known)."""
    q = (
        select(
            db.spaces.c.location_id,
            db.spaces.c.category_id,
            db.slots.c.start,
            db.slots.c.first_seen_at,
            db.slots.c.booked_at,
        )
        .join(db.spaces, db.spaces.c.id == db.slots.c.space_id)
        .join(db.categories, db.categories.c.id == db.spaces.c.category_id)
        .where(db.slots.c.start < now, db.slots.c.status != "gone")
    )
    if location_ids:
        q = q.where(db.spaces.c.location_id.in_(location_ids))
    if category_ids:
        q = q.where(db.spaces.c.category_id.in_(category_ids))
    if kind == "room":
        q = q.where(~db.categories.c.is_seat_booking)
    elif kind == "seat":
        q = q.where(db.categories.c.is_seat_booking)
    if since:
        q = q.where(db.slots.c.start >= since)

    out = []
    for r in conn.execute(q):
        out.append(
            Observed(
                location_id=r.location_id,
                category_id=r.category_id,
                start_local=r.start.astimezone(LONDON),
                watched_from=_hours_before(r.start, r.first_seen_at),
                booked_lead=_hours_before(r.start, r.booked_at) if r.booked_at else None,
                first_seen_at=r.first_seen_at,
            )
        )
    return out


def _hours_before(start: datetime, t: datetime) -> float:
    return (start - t).total_seconds() / 3600


def availability_curve(obs: list[Observed], lead_hours: list[int] = LEAD_HOURS) -> list[CurvePoint]:
    points = []
    for h in lead_hours:
        watched = [o for o in obs if o.watched_from >= h]
        # Free at lead h: never booked, or booked less than h hours before start.
        free = sum(1 for o in watched if o.booked_lead is None or o.booked_lead < h)
        n = len(watched)
        points.append(CurvePoint(h, free / n if n >= MIN_SAMPLE else None, n))
    return points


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


def booked_share(obs: list[Observed]) -> float | None:
    if len(obs) < MIN_SAMPLE:
        return None
    return sum(1 for o in obs if o.booked_lead is not None) / len(obs)


def summarise(
    conn: Connection, now: datetime, location_id: int, kind: str = "room", since: datetime | None = None
) -> Summary:
    obs = load_observed(conn, now, location_ids=[location_id], kind=kind, since=since)
    hours = book_by(availability_curve(obs))
    by_band = {}
    for band in BANDS:
        sub = [o for o in obs if band_of(o.start_local.hour) == band]
        if not sub:
            continue
        h = book_by(availability_curve(sub))
        by_band[band] = {
            "slots": len(sub),
            "booked_share": booked_share(sub),
            "book_by_hours": h,
            "advice": advice_text(h),
        }
    return Summary(
        location_id=location_id,
        kind=kind,
        slots=len(obs),
        data_since=min((o.start_local for o in obs), default=None),
        booked_share=booked_share(obs),
        book_by_hours=hours,
        advice=advice_text(hours),
        by_band=by_band,
    )


def heatmap(obs: list[Observed]) -> list[dict]:
    """Share booked by start time, per weekday (0 = Monday) and local hour."""
    cells: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for o in obs:
        c = cells[(o.start_local.weekday(), o.start_local.hour)]
        c[0] += 1
        c[1] += o.booked_lead is not None
    return [
        {"weekday": wd, "hour": hr, "slots": n, "booked_share": b / n if n >= MIN_SAMPLE // 3 else None}
        for (wd, hr), (n, b) in sorted(cells.items())
    ]


def release_pattern(conn: Connection, obs: list[Observed]) -> dict:
    """When do new slots appear? Ignores slots already open when collection began."""
    first_run = conn.execute(select(func.min(db.runs.c.started_at)).where(db.runs.c.ok)).scalar()
    if first_run is None:
        return {"slots": 0}
    cutoff = first_run + timedelta(minutes=1)
    fresh = [o for o in obs if o.first_seen_at > cutoff]
    if len(fresh) < MIN_SAMPLE:
        return {"slots": len(fresh), "days_ahead": None, "hour": None}
    days = Counter((o.start_local.date() - o.first_seen_at.astimezone(LONDON).date()).days for o in fresh)
    hours = Counter(o.first_seen_at.astimezone(LONDON).hour for o in fresh)
    return {
        "slots": len(fresh),
        "days_ahead": days.most_common(1)[0][0],
        "hour": hours.most_common(1)[0][0],  # observed hour; real release is up to 30 min earlier
        "days_ahead_counts": dict(sorted(days.items())),
        "hour_counts": dict(sorted(hours.items())),
    }
