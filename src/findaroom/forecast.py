"""Forecasts v2: how far ahead do you need to book, for *this* situation?

The question is "will a room still be free if I book h hours ahead?", and the
answer depends on the library, the part of the academic year, the time of day,
weekday or weekend, and how big a room you need. Splitting the history that
finely leaves little data in each cell, so estimates borrow strength from the
broader situation, step by step (hierarchical shrinkage):

    all libraries → library → academic period → time of day → weekday/weekend → room size

At each step the share still free at lead h is

    p = (free + K · p_parent) / (watched + K)

so a cell with plenty of data speaks for itself, and a thin one leans on its
parent. Counts are weighted by recency (half-life ``HALF_LIFE_DAYS``) so the
forecast follows trends, and advice uses a pessimistic bound (``Z`` standard
errors below the estimate) so "book 2 days ahead" holds even when the estimate
is a little optimistic.

Input is ``slot_stats`` (see ``rollup``). ``backtest`` measures how well this
predicts weeks it hasn't seen, against a naive baseline.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy import case, func, literal, select
from sqlalchemy.engine import Connection

from . import db, terms
from .insights import BANDS, advice_text, book_by
from .insights import CurvePoint as _CurvePoint

LEADS = db.STAT_LEADS
N = len(LEADS)
K = 20.0  # prior strength, in slots: how much a cell leans on its parent
HALF_LIFE_DAYS = 28.0
Z = 1.28  # one-sided ~90% bound for advice
MIN_SAMPLE = 30  # raw slots watched at a lead (at library level) before reporting it
CAP_BUCKETS = ((1, 4, "up to 4"), (5, 7, "5-7"), (8, 999, "8+"))  # room capacity ranges

ALL = "*"  # wildcard library


def cap_bucket(capacity: int) -> int:
    for i, (lo, hi, _) in enumerate(CAP_BUCKETS):
        if lo <= capacity <= hi:
            return i
    return 0


def cap_bucket_for_people(people: int) -> int:
    """Smallest capacity bucket that can hold the group."""
    for i, (_, hi, _) in enumerate(CAP_BUCKETS):
        if people <= hi:
            return i
    return len(CAP_BUCKETS) - 1


def daytype_of(day: date) -> str:
    return "weekend" if day.weekday() >= 5 else "weekday"


# --------------------------------------------------------------------------- loading


@dataclass
class Cell:
    """Counts for one (day, library, band, capacity bucket)."""

    day: date
    location_id: int
    band: str
    cap: int
    slots: int
    booked: int
    cancelled: int
    w: list[int]
    f: list[int]


def _band_case():
    col = db.slot_stats.c.hour
    whens = []
    for name, (lo, hi) in BANDS.items():
        if hi <= 24:
            whens.append((col.between(lo, hi - 1), literal(name)))
    return case(*whens, else_=literal("night"))


def _cap_case():
    col = db.slot_stats.c.capacity
    return case(
        *[(col.between(lo, hi), literal(i)) for i, (lo, hi, _) in enumerate(CAP_BUCKETS)], else_=literal(0)
    )


def load_cells(conn: Connection, kind: str = "room", location_ids: list[int] | None = None) -> list[Cell]:
    t = db.slot_stats
    band, cap = _band_case().label("band"), _cap_case().label("cap")
    sums = [func.sum(t.c[f"w_{h}"]) for h in LEADS] + [func.sum(t.c[f"f_{h}"]) for h in LEADS]
    q = (
        select(
            t.c.day,
            t.c.location_id,
            band,
            cap,
            func.sum(t.c.slots),
            func.sum(t.c.booked),
            func.sum(t.c.cancelled),
            *sums,
        )
        .where(t.c.is_seat == (kind == "seat"))
        .group_by(t.c.day, t.c.location_id, band, cap)
    )
    if location_ids:
        q = q.where(t.c.location_id.in_(location_ids))
    out = []
    for r in conn.execute(q):
        vals = [int(v or 0) for v in r[7:]]
        out.append(
            Cell(
                date.fromisoformat(r[0]),
                r[1],
                r[2],
                int(r[3]),
                int(r[4]),
                int(r[5]),
                int(r[6]),
                vals[:N],
                vals[N:],
            )
        )
    return out


# --------------------------------------------------------------------------- the model


@dataclass
class Sums:
    w: list[float] = field(default_factory=lambda: [0.0] * N)  # recency-weighted watched
    f: list[float] = field(default_factory=lambda: [0.0] * N)  # recency-weighted free
    raw_w: list[int] = field(default_factory=lambda: [0] * N)
    slots: int = 0
    booked: int = 0
    cancelled: int = 0

    def add(self, c: Cell, weight: float) -> None:
        for i in range(N):
            if c.w[i]:
                self.w[i] += c.w[i] * weight
                self.f[i] += c.f[i] * weight
                self.raw_w[i] += c.w[i]
        self.slots += c.slots
        self.booked += c.booked
        self.cancelled += c.cancelled

    def merge(self, o: Sums) -> None:
        for i in range(N):
            self.w[i] += o.w[i]
            self.f[i] += o.f[i]
            self.raw_w[i] += o.raw_w[i]
        self.slots += o.slots
        self.booked += o.booked
        self.cancelled += o.cancelled


@dataclass
class Estimate:
    hours: int
    free: float  # shrunk estimate of the share still free at this lead
    free_low: float  # pessimistic bound, used for advice
    sample: int  # raw slots watched at this lead, at the most specific level
    known: bool  # enough data at library level to report this lead


class Model:
    """Counts per situation, fitted on cells before ``as_of``."""

    def __init__(self, cells: list[Cell], as_of: date):
        self.as_of = as_of
        # Leaves: (library, period, band, daytype, cap), with the library also
        # summed into ALL so "all libraries" works the same way.
        self.leaves: dict[tuple, Sums] = defaultdict(Sums)
        self.first_day: date | None = None
        for c in cells:
            if c.day >= as_of:
                continue
            weight = 0.5 ** ((as_of - c.day).days / HALF_LIFE_DAYS)
            period, daytype = terms.period_of(c.day), daytype_of(c.day)
            for loc in (c.location_id, ALL):
                self.leaves[(loc, period, c.band, daytype, c.cap)].add(c, weight)
            if self.first_day is None or c.day < self.first_day:
                self.first_day = c.day
        # Prefix sums for the hierarchy: (), (loc,), (loc, period), ...
        self.levels: dict[tuple, Sums] = defaultdict(Sums)
        for key, s in self.leaves.items():
            if key[0] != ALL:
                self.levels[()].merge(s)
            for n in range(1, 5):
                self.levels[key[:n]].merge(s)

    def _chain(self, location: int | None, period, band, daytype, caps) -> list[Sums]:
        loc = location if location is not None else ALL
        chain = [self.levels[()]]
        if loc != ALL:
            chain.append(self.levels[(loc,)])
        prefix: tuple = (loc,)
        for dim in (period, band, daytype):
            if dim is None:
                break
            prefix = (*prefix, dim)
            chain.append(self.levels[prefix])
        else:
            if caps is not None:
                s = Sums()
                for cap in caps:
                    leaf = self.leaves.get((*prefix, cap))
                    if leaf:
                        s.merge(leaf)
                chain.append(s)
        return chain

    def estimate(
        self,
        location: int | None = None,
        period: str | None = None,
        band: str | None = None,
        daytype: str | None = None,
        caps: list[int] | None = None,
    ) -> list[Estimate]:
        chain = self._chain(location, period, band, daytype, caps)
        base = self.levels[(location if location is not None else ALL,)]  # library level decides "known"
        out = []
        for i, h in enumerate(LEADS):
            p = 0.5
            for s in chain:
                p = (s.f[i] + K * p) / (s.w[i] + K)
            n_eff = chain[-1].w[i] + K
            low = max(0.0, p - Z * math.sqrt(p * (1 - p) / n_eff))
            out.append(Estimate(h, p, low, chain[-1].raw_w[i], base.raw_w[i] >= MIN_SAMPLE))
        return out

    def band_slots(self, location: int | None, band: str) -> int:
        """Slots ever seen in this time-of-day band, across all periods."""
        loc = location if location is not None else ALL
        return sum(s.slots for (lo, _, b, _, _), s in self.leaves.items() if lo == loc and b == band)

    def sums(self, location: int | None = None, period: str | None = None) -> Sums:
        loc = location if location is not None else ALL
        if period is None:
            return self.levels[()] if loc == ALL else self.levels[(loc,)]
        return self.levels[(loc, period)]


def book_by_hours(est: list[Estimate]) -> int | None:
    """Longest lead at which the pessimistic estimate is still over 50% free."""
    return book_by([_CurvePoint(e.hours, e.free_low if e.known else None, e.sample) for e in est])


# --------------------------------------------------------------------------- answers for the API


@dataclass
class Advice:
    period: str
    period_label: str
    period_slots: int  # slots from this period in the history (0: borrowed from others)
    book_by_hours: int | None
    advice: str
    curve: list[Estimate]


def advise(model: Model, location: int | None, day: date, band: str | None = None, people: int | None = None):
    period = terms.period_of(day)
    caps = None
    if people is not None:
        first = cap_bucket_for_people(people)
        caps = list(range(first, len(CAP_BUCKETS)))
    est = model.estimate(location, period, band, daytype_of(day) if band else None, caps)
    hours = book_by_hours(est)
    return Advice(
        period=period,
        period_label=terms.LABELS[period],
        period_slots=model.sums(location, period).slots,
        book_by_hours=hours,
        advice=advice_text(hours),
        curve=est,
    )


def share(num: int, den: int) -> float | None:
    return num / den if den >= MIN_SAMPLE else None


def heatmap(conn: Connection, kind: str = "room", location_ids: list[int] | None = None) -> list[dict]:
    """Share of slots booked by the time they start, per weekday (0 = Monday) and hour."""
    t = db.slot_stats
    q = (
        select(t.c.day, t.c.hour, func.sum(t.c.slots), func.sum(t.c.booked))
        .where(t.c.is_seat == (kind == "seat"))
        .group_by(t.c.day, t.c.hour)
    )
    if location_ids:
        q = q.where(t.c.location_id.in_(location_ids))
    cells: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    for day, hour, n, booked in conn.execute(q):
        c = cells[(date.fromisoformat(day).weekday(), hour)]
        c[0] += int(n)
        c[1] += int(booked)
    return [
        {"weekday": wd, "hour": hr, "slots": n, "booked_share": b / n if n >= MIN_SAMPLE // 3 else None}
        for (wd, hr), (n, b) in sorted(cells.items())
    ]


def release(conn: Connection, kind: str = "room", location_ids: list[int] | None = None) -> dict:
    """When new days open: the most common days-ahead and local hour of first sighting."""
    t = db.release_stats
    q = select(t.c.days_ahead, t.c.hour, func.sum(t.c.slots)).where(t.c.is_seat == (kind == "seat"))
    if location_ids:
        q = q.where(t.c.location_id.in_(location_ids))
    rows = conn.execute(q.group_by(t.c.days_ahead, t.c.hour)).all()
    total = sum(int(n) for *_, n in rows)
    if total < MIN_SAMPLE:
        return {"slots": total, "days_ahead": None, "hour": None}
    by_days: dict[int, int] = defaultdict(int)
    by_hour: dict[int, int] = defaultdict(int)
    for d, h, n in rows:
        by_days[d] += int(n)
        by_hour[h] += int(n)
    return {
        "slots": total,
        "days_ahead": max(by_days, key=by_days.get),
        "hour": max(by_hour, key=by_hour.get),  # observed; the real release is up to 30 min earlier
        "days_ahead_counts": dict(sorted(by_days.items())),
        "hour_counts": dict(sorted(by_hour.items())),
    }


# --------------------------------------------------------------------------- backtest

BACKTEST_KEY = "backtest"
MIN_TRAIN_DAYS = 14


def backtest(cells: list[Cell], today: date) -> dict:
    """Predict each past week from the weeks before it; score against what happened.

    Brier score: mean squared error of "still free at lead h" predictions, over
    every (slot, lead) we watched. Lower is better. The baseline predicts each
    lead's overall free share from the training weeks, ignoring library, period,
    time and size. Skill = 1 - model / baseline: above 0 means the model helps.
    """
    if not cells:
        return {"weeks": 0}
    first = min(c.day for c in cells)
    week = first + timedelta(days=MIN_TRAIN_DAYS)
    week -= timedelta(days=week.weekday())  # Monday
    if week <= first:
        week += timedelta(days=7)
    brier = base_brier = 0.0
    n = 0
    weeks = 0
    bins = [[0.0, 0.0, 0] for _ in range(10)]  # predicted sum, observed free sum, count
    by_week: dict[date, list[Cell]] = defaultdict(list)
    for c in cells:
        by_week[c.day - timedelta(days=c.day.weekday())].append(c)
    while week + timedelta(days=7) <= today:
        test = by_week.get(week, [])
        if test:
            model = Model(cells, week)
            root = model.levels[()]
            baseline = [root.f[i] / root.w[i] if root.w[i] else 0.5 for i in range(N)]
            cache: dict[tuple, list[Estimate]] = {}
            for c in test:
                key = (c.location_id, terms.period_of(c.day), c.band, daytype_of(c.day), c.cap)
                if key not in cache:
                    cache[key] = model.estimate(key[0], key[1], key[2], key[3], [key[4]])
                est = cache[key]
                for i in range(N):
                    w, f = c.w[i], c.f[i]
                    if not w:
                        continue
                    p, b = est[i].free, baseline[i]
                    brier += f * (1 - p) ** 2 + (w - f) * p**2
                    base_brier += f * (1 - b) ** 2 + (w - f) * b**2
                    n += w
                    k = min(int(p * 10), 9)
                    bins[k][0] += p * w
                    bins[k][1] += f
                    bins[k][2] += w
            weeks += 1
        week += timedelta(days=7)
    if not n:
        return {"weeks": 0}
    return {
        "weeks": weeks,
        "predictions": n,
        "brier": brier / n,
        "baseline_brier": base_brier / n,
        "skill": 1 - brier / base_brier if base_brier else None,
        "calibration": [
            {"lo": i / 10, "hi": (i + 1) / 10, "predicted": p / c, "observed": o / c, "n": c}
            for i, (p, o, c) in enumerate(bins)
            if c
        ],
    }


def store_backtest(engine, today: date) -> dict:
    from .rollup import set_meta

    with engine.connect() as conn:
        cells = load_cells(conn, "room")
    result = backtest(cells, today)
    result["computed_on"] = today.isoformat()
    with engine.begin() as conn:
        set_meta(conn, BACKTEST_KEY, json.dumps(result))
    return result


def load_backtest(conn: Connection) -> dict:
    from .rollup import get_meta

    raw = get_meta(conn, BACKTEST_KEY)
    return json.loads(raw) if raw else {"weeks": 0}
