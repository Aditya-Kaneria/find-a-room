"""Roll finished slots up into ``slot_stats`` and ``release_stats``, then prune.

Runs after each collection. A slot's outcome is final once it has started, so
each full hour is rolled up exactly once: the watermark (``meta``
``rolled_up_until``) moves forward in the same transaction that writes the
statistics, so a crash can't count anything twice.

Raw past slots are kept for ``RAW_KEEP`` (for debugging and re-rolling after a
bug fix), then deleted. Future slots are never touched: the collector needs
them to spot changes.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Connection, Engine

from . import db
from .collect import LONDON

SETTLE = timedelta(hours=2)  # roll up slots this long after they start
CHUNK = timedelta(days=1)  # one transaction per day of history
RAW_KEEP = timedelta(days=14)
WATERMARK = "rolled_up_until"
LEADS = db.STAT_LEADS


@dataclass
class RollupResult:
    buckets: int = 0
    slots: int = 0
    pruned_slots: int = 0
    pruned_changes: int = 0


def get_meta(conn: Connection, key: str) -> str | None:
    return conn.execute(select(db.meta.c.value).where(db.meta.c.key == key)).scalar()


def set_meta(conn: Connection, key: str, value: str) -> None:
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    stmt = insert(db.meta).values(key=key, value=value, updated_at=db.utcnow())
    conn.execute(
        stmt.on_conflict_do_update(index_elements=["key"], set_={"value": value, "updated_at": db.utcnow()})
    )


def _floor_hour(t: datetime) -> datetime:
    return t.replace(minute=0, second=0, microsecond=0)


def _hours_before(start: datetime, t: datetime) -> float:
    return (start - t).total_seconds() / 3600


def _upsert_add(conn: Connection, table, rows: list[dict], keys: list[str]) -> None:
    """Insert rows; where a key already exists, add the counts.

    The only clash is the repeated local hour when the clocks go back, which
    can land in two different chunks.
    """
    if not rows:
        return
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    stmt = insert(table)
    counts = [c for c in rows[0] if c not in keys and c not in ("location_id", "is_seat")]
    stmt = stmt.on_conflict_do_update(
        index_elements=keys, set_={c: getattr(table.c, c) + getattr(stmt.excluded, c) for c in counts}
    )
    conn.execute(stmt, rows)


def _roll_chunk(conn: Connection, start: datetime, end: datetime, release_from: datetime | None) -> int:
    rows = conn.execute(
        select(
            db.slots.c.start,
            db.slots.c.status,
            db.slots.c.first_seen_at,
            db.slots.c.booked_at,
            db.spaces.c.location_id,
            db.spaces.c.category_id,
            db.spaces.c.capacity,
            db.categories.c.is_seat_booking,
        )
        .join(db.spaces, db.spaces.c.id == db.slots.c.space_id)
        .join(db.categories, db.categories.c.id == db.spaces.c.category_id)
        .where(db.slots.c.start >= start, db.slots.c.start < end, db.slots.c.status != "gone")
    ).all()

    buckets: dict[tuple, dict] = {}
    releases: dict[tuple, int] = defaultdict(int)
    for r in rows:
        local = r.start.astimezone(LONDON)
        key = (local.date().isoformat(), local.hour, r.category_id, r.capacity)
        b = buckets.get(key)
        if b is None:
            b = buckets[key] = {
                "day": key[0],
                "hour": key[1],
                "category_id": r.category_id,
                "capacity": r.capacity,
                "location_id": r.location_id,
                "is_seat": bool(r.is_seat_booking),
                "slots": 0,
                "booked": 0,
                "cancelled": 0,
                **{f"w_{h}": 0 for h in LEADS},
                **{f"f_{h}": 0 for h in LEADS},
            }
        b["slots"] += 1
        watched_from = _hours_before(r.start, r.first_seen_at)
        booked_lead = _hours_before(r.start, r.booked_at) if r.booked_at else None
        if booked_lead is not None:
            b["booked"] += 1
            if r.status == "free":
                b["cancelled"] += 1
        for h in LEADS:
            if watched_from >= h:
                b[f"w_{h}"] += 1
                # Free at lead h: never booked, or first booked less than h hours before.
                # (A later cancellation doesn't count: conservative.)
                if booked_lead is None or booked_lead < h:
                    b[f"f_{h}"] += 1
        if release_from and r.first_seen_at > release_from:
            seen = r.first_seen_at.astimezone(LONDON)
            days_ahead = (local.date() - seen.date()).days
            releases[(r.location_id, bool(r.is_seat_booking), days_ahead, seen.hour)] += 1

    _upsert_add(conn, db.slot_stats, list(buckets.values()), ["day", "hour", "category_id", "capacity"])
    _upsert_add(
        conn,
        db.release_stats,
        [
            {"location_id": loc, "is_seat": seat, "days_ahead": d, "hour": h, "slots": n}
            for (loc, seat, d, h), n in releases.items()
        ],
        ["location_id", "is_seat", "days_ahead", "hour"],
    )
    return len(rows)


def rollup(engine: Engine, now: datetime | None = None) -> RollupResult:
    now = now or db.utcnow()
    cutoff = _floor_hour(now - SETTLE)
    out = RollupResult()
    with engine.connect() as conn:
        mark_s = get_meta(conn, WATERMARK)
        mark = datetime.fromisoformat(mark_s) if mark_s else None
        if mark is None:
            first = conn.execute(select(func.min(db.slots.c.start))).scalar()
            if first is None:
                return out
            mark = _floor_hour(first)
        # Slots already open when collection began say nothing about release times.
        first_run = conn.execute(select(func.min(db.runs.c.started_at)).where(db.runs.c.ok)).scalar()
    release_from = first_run + timedelta(minutes=1) if first_run else None

    while mark < cutoff:
        end = min(mark + CHUNK, cutoff)
        with engine.begin() as conn:
            out.slots += _roll_chunk(conn, mark, end, release_from)
            set_meta(conn, WATERMARK, end.isoformat())
        mark = end

    with engine.connect() as conn:
        out.buckets = conn.execute(select(func.count()).select_from(db.slot_stats)).scalar()
    out.pruned_slots, out.pruned_changes = prune_raw(engine, now, mark)
    return out


def prune_raw(engine: Engine, now: datetime, rolled_up_until: datetime) -> tuple[int, int]:
    """Delete raw past slots that are rolled up and older than RAW_KEEP."""
    before = min(now - RAW_KEEP, rolled_up_until)
    with engine.begin() as conn:
        n_changes = conn.execute(db.slot_changes.delete().where(db.slot_changes.c.start < before)).rowcount
        n_slots = conn.execute(db.slots.delete().where(db.slots.c.start < before)).rowcount
    return n_slots, n_changes
