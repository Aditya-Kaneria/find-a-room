"""One collector run: fetch every category's availability and record what changed.

Run it on a schedule (every 30 minutes). Each run:

1. Re-discovers locations, categories and spaces if the last discovery is
   older than ``DISCOVERY_EVERY`` (about 23 requests, once a day).
2. Fetches the availability grid for each category: one request each, covering
   the whole booking window.
3. Compares it with the stored state of future slots and writes only new
   slots and status changes, all in one transaction. A crashed run therefore
   leaves no partial data, only its ``runs`` row with ``ok = false``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, bindparam, func, select, update
from sqlalchemy.engine import Connection, Engine

from . import db
from .libcal import Category, CategoryPage, LibCalClient, Slot, Space

log = logging.getLogger(__name__)

LONDON = ZoneInfo("Europe/London")
DISCOVERY_EVERY = timedelta(hours=20)
DAYS_AHEAD = 14  # ask for more than LibCal allows; it returns only its window


@dataclass
class RunStats:
    requests: int = 0
    slots_seen: int = 0
    new_slots: int = 0
    changes: int = 0
    discovered: bool = False
    failed_categories: list[int] = field(default_factory=list)
    unknown_items: int = 0


def local_to_utc(text: str) -> datetime:
    """LibCal's "YYYY-MM-DD HH:MM:SS" Europe/London wall time -> aware UTC."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=LONDON).astimezone(UTC)


# --------------------------------------------------------------------------- discovery


def last_discovery(conn: Connection) -> datetime | None:
    return conn.execute(
        select(func.max(db.runs.c.started_at)).where(db.runs.c.ok, db.runs.c.discovered)
    ).scalar()


def save_discovery(conn: Connection, pages: list[CategoryPage], now: datetime) -> None:
    loc_names = {loc.id: loc.name for p in pages for loc in p.location_options}

    names = {fid: name for p in pages for fid, name in p.features.items()}
    known = {r.id for r in conn.execute(select(db.features.c.id))}
    for fid, name in sorted(names.items()):
        if fid in known:
            conn.execute(db.features.update().where(db.features.c.id == fid).values(name=name))
        else:
            conn.execute(db.features.insert().values(id=fid, name=name))

    existing_locs = {r.id for r in conn.execute(select(db.locations.c.id))}
    for lid in sorted({p.category.location_id for p in pages}):
        row = {"id": lid, "name": loc_names.get(lid, f"Location {lid}")}
        if lid in existing_locs:
            conn.execute(db.locations.update().where(db.locations.c.id == lid).values(row))
        else:
            conn.execute(db.locations.insert().values(row))

    existing_cats = {r.id for r in conn.execute(select(db.categories.c.id))}
    conn.execute(db.categories.update().values(active=False))
    for p in pages:
        c = p.category
        row = {
            "id": c.id,
            "location_id": c.location_id,
            "name": c.name,
            "is_seat_booking": c.is_seat_booking,
            "active": True,
        }
        if c.id in existing_cats:
            conn.execute(db.categories.update().where(db.categories.c.id == c.id).values(row))
        else:
            conn.execute(db.categories.insert().values(row))

    existing = {r.key: r.id for r in conn.execute(select(db.spaces.c.key, db.spaces.c.id))}
    conn.execute(db.spaces.update().values(active=False))
    for p in pages:
        for s in p.spaces:
            row = {
                "item_id": s.item_id,
                "location_id": s.location_id,
                "category_id": s.category_id,
                "name": s.name,
                "capacity": s.capacity,
                "grouping": s.grouping,
                "url": s.url,
                "filter_ids": ",".join(map(str, s.filter_ids)),
                "active": True,
                "last_seen_at": now,
            }
            if s.key in existing:
                conn.execute(db.spaces.update().where(db.spaces.c.key == s.key).values(row))
            else:
                conn.execute(db.spaces.insert().values(key=s.key, first_seen_at=now, **row))


def load_pages(conn: Connection) -> list[CategoryPage]:
    """Rebuild the category list from the database (for runs without discovery)."""
    cats = conn.execute(select(db.categories).where(db.categories.c.active)).all()
    sp = conn.execute(select(db.spaces).where(db.spaces.c.active)).all()
    by_cat: dict[int, list[Space]] = {}
    for s in sp:
        by_cat.setdefault(s.category_id, []).append(
            Space(
                key=s.key,
                item_id=s.item_id,
                location_id=s.location_id,
                category_id=s.category_id,
                name=s.name,
                capacity=s.capacity,
                grouping=s.grouping,
                url=s.url,
                filter_ids=tuple(int(x) for x in s.filter_ids.split(",") if x),
            )
        )
    return [
        CategoryPage(
            category=Category(c.id, c.location_id, c.name, c.is_seat_booking),
            spaces=by_cat.get(c.id, []),
            location_options=[],
            category_options=[],
        )
        for c in cats
    ]


# --------------------------------------------------------------------------- diffing


def previous_observation(conn: Connection, category_id: int) -> datetime | None:
    """Start time of the last successful run that fetched this category."""
    for r in conn.execute(
        select(db.runs.c.started_at, db.runs.c.failed_categories)
        .where(db.runs.c.ok)
        .order_by(db.runs.c.started_at.desc())
        .limit(50)
    ):
        if str(category_id) not in r.failed_categories.split(","):
            return r.started_at
    return None


def apply_category(
    conn: Connection,
    page: CategoryPage,
    fetched: list[Slot],
    key_to_id: dict[str, int],
    now: datetime,
    stats: RunStats,
) -> None:
    prefix = "s" if page.category.is_seat_booking else "e"
    space_ids = [key_to_id[s.key] for s in page.spaces if s.key in key_to_id]
    if not space_ids:
        return

    # Current observation, future slots only.
    observed: dict[tuple[int, datetime], tuple[str, int]] = {}
    for s in fetched:
        space_id = key_to_id.get(f"{prefix}{s.item_id}")
        if space_id is None:
            stats.unknown_items += 1
            continue
        start = local_to_utc(s.start)
        if start <= now:
            continue
        minutes = int((local_to_utc(s.end) - start).total_seconds() // 60)
        observed[(space_id, start)] = (s.status, minutes)
    stats.slots_seen += len(observed)

    stored = {
        (r.space_id, r.start): r
        for r in conn.execute(
            select(
                db.slots.c.space_id,
                db.slots.c.start,
                db.slots.c.status,
                db.slots.c.booked_at,
            ).where(db.slots.c.space_id.in_(space_ids), db.slots.c.start > now)
        )
    }

    # An empty grid for a category that had future slots is far more likely a
    # hiccup than every room closing at once: treat it as a failed fetch.
    if not observed and any(r.status != "gone" for r in stored.values()):
        raise RuntimeError("empty availability for a category with known future slots")

    prev = previous_observation(conn, page.category.id) or now

    inserts, updates, changes = [], [], []
    for (space_id, start), (status, minutes) in observed.items():
        row = stored.get((space_id, start))
        if row is None:
            inserts.append(
                {
                    "space_id": space_id,
                    "start": start,
                    "minutes": minutes,
                    "status": status,
                    "first_seen_at": now,
                    "first_status": status,
                    "booked_at": now if status == "booked" else None,
                    "free_until": None,
                    "last_changed_at": now,
                    "n_changes": 0,
                }
            )
        elif row.status != status:
            first_booking = status == "booked" and row.booked_at is None
            updates.append(
                {
                    "b_space_id": space_id,
                    "b_start": start,
                    "status": status,
                    "booked_at": now if first_booking else row.booked_at,
                    "free_until": prev if first_booking else None,
                    "set_free_until": first_booking,
                }
            )
            changes.append((space_id, start, row.status, status))

    # Slots that vanished from the grid (closures, removed rooms).
    for (space_id, start), row in stored.items():
        if (space_id, start) not in observed and row.status != "gone":
            updates.append(
                {
                    "b_space_id": space_id,
                    "b_start": start,
                    "status": "gone",
                    "booked_at": row.booked_at,
                    "free_until": None,
                    "set_free_until": False,
                }
            )
            changes.append((space_id, start, row.status, "gone"))

    if inserts:
        conn.execute(db.slots.insert(), inserts)

    key = and_(
        db.slots.c.space_id == bindparam("b_space_id"),
        db.slots.c.start == bindparam("b_start"),
    )
    common = {
        "status": bindparam("status"),
        "booked_at": bindparam("booked_at"),
        "last_changed_at": now,
        "n_changes": db.slots.c.n_changes + 1,
    }
    first_bookings = [u for u in updates if u["set_free_until"]]
    others = [u for u in updates if not u["set_free_until"]]
    if first_bookings:
        conn.execute(
            update(db.slots).where(key).values(**common, free_until=bindparam("free_until")),
            [{k: v for k, v in u.items() if k != "set_free_until"} for u in first_bookings],
        )
    if others:
        conn.execute(
            update(db.slots).where(key).values(**common),
            [{k: v for k, v in u.items() if k not in ("set_free_until", "free_until")} for u in others],
        )
    if changes:
        conn.execute(
            db.slot_changes.insert(),
            [
                {
                    "space_id": sid,
                    "start": st,
                    "old_status": old,
                    "new_status": new,
                    "prev_observed_at": prev,
                    "observed_at": now,
                }
                for sid, st, old, new in changes
            ],
        )

    stats.new_slots += len(inserts)
    stats.changes += len(changes)


# --------------------------------------------------------------------------- run


def run(
    engine: Engine,
    client: LibCalClient | None = None,
    *,
    force_discovery: bool = False,
    days_ahead: int = DAYS_AHEAD,
    now: datetime | None = None,
) -> RunStats:
    now = now or db.utcnow()
    stats = RunStats()
    own_client = client is None
    client = client or LibCalClient()

    with engine.begin() as conn:
        run_id = conn.execute(db.runs.insert().values(started_at=now)).inserted_primary_key[0]

    try:
        with engine.begin() as conn:
            last = last_discovery(conn)
            has_categories = conn.execute(select(func.count()).select_from(db.categories)).scalar()
            if force_discovery or not has_categories or last is None or now - last > DISCOVERY_EVERY:
                pages = client.discover()
                save_discovery(conn, pages, now)
                stats.discovered = True
                log.info("discovery: %d categories, %d spaces", len(pages), sum(len(p.spaces) for p in pages))
            else:
                pages = load_pages(conn)

            key_to_id = {r.key: r.id for r in conn.execute(select(db.spaces.c.key, db.spaces.c.id))}
            today = now.astimezone(LONDON).date()
            end = today + timedelta(days=days_ahead)

            for page in pages:
                cat = page.category
                try:
                    fetched = client.availability(page, today, end)
                    with conn.begin_nested():  # savepoint: one bad category can't spoil the rest
                        apply_category(conn, page, fetched, key_to_id, now, stats)
                except Exception as e:  # noqa: BLE001 - keep collecting other categories
                    log.warning("category %s (%s) failed: %s", cat.id, cat.name, e)
                    stats.failed_categories.append(cat.id)

            stats.requests = client.request_count
            conn.execute(
                db.runs.update()
                .where(db.runs.c.id == run_id)
                .values(
                    finished_at=db.utcnow(),
                    ok=True,
                    discovered=stats.discovered,
                    requests=stats.requests,
                    slots_seen=stats.slots_seen,
                    new_slots=stats.new_slots,
                    changes=stats.changes,
                    failed_categories=",".join(map(str, stats.failed_categories)),
                )
            )
    except Exception as e:
        with engine.begin() as conn:
            conn.execute(
                db.runs.update()
                .where(db.runs.c.id == run_id)
                .values(
                    finished_at=db.utcnow(), ok=False, requests=client.request_count, error=repr(e)[:2000]
                )
            )
        raise
    finally:
        if own_client:
            client.close()

    return stats
