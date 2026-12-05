"""Up-to-date availability for the API.

The collector's data can be up to 30 minutes old, which is too stale for "can
I book this room right now?". So the API fetches LibCal itself, on demand:

* One request per category covers its whole booking window, and the result is
  cached for ``CACHE_TTL``. Nobody using the site means no requests to UCL;
  many people using it still means at most one request per category per TTL.
* The cache is shared through the database. Serverless hosts run several
  instances, so before asking UCL an instance checks whether another one has
  fetched recently, and takes a short lease so only one of them fetches at a
  time. However busy the site gets, UCL sees about one request per category
  per ``CACHE_TTL``.
* Concurrent requests within an instance share one fetch.
* If LibCal can't be reached, it falls back to what the collector last stored,
  and waits ``FAILURE_BACKOFF`` before trying UCL again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from . import collect, db
from .libcal import AsyncLibCalClient, CategoryPage

log = logging.getLogger(__name__)

CACHE_TTL = timedelta(minutes=3)
CATALOGUE_TTL = timedelta(hours=1)
LEASE = timedelta(seconds=20)  # how long one instance may take to fetch a category
FAILURE_BACKOFF = timedelta(seconds=60)  # after UCL fails, nobody retries for this long
PEER_WAIT_S = 4.0  # how long to wait for another instance's fetch to land
SHARED_MAX_AGE = timedelta(minutes=15)  # older shared data loses to the collector's


@dataclass(frozen=True)
class SpaceInfo:
    id: int
    key: str
    item_id: int
    name: str
    capacity: int
    kind: str  # "room" (whole room, has a capacity) or "seat" (single desk/pod)
    location_id: int
    location_name: str
    category_id: int
    category_name: str
    url: str
    features: tuple[int, ...] = ()


@dataclass(frozen=True)
class LiveSlot:
    start: datetime  # UTC
    end: datetime
    status: str


@dataclass
class CategoryAvailability:
    category_id: int
    slots: dict[int, list[LiveSlot]]  # space id -> slots sorted by start
    as_of: datetime
    source: str  # "live" | "stored"


class Catalogue:
    """Locations, categories and spaces, loaded from the collector's tables."""

    def __init__(self, engine: Engine):
        self.engine = engine
        self.loaded_at = 0.0
        self.pages: dict[int, CategoryPage] = {}
        self.spaces: dict[int, SpaceInfo] = {}
        self.locations: dict[int, str] = {}
        self.categories: dict[int, tuple[int, str, bool]] = {}  # id -> (location, name, is_seat)
        self.features: dict[int, str] = {}  # feature id -> LibCal's name

    def refresh_if_stale(self) -> None:
        if time.monotonic() - self.loaded_at < CATALOGUE_TTL.total_seconds() and self.spaces:
            return
        with self.engine.connect() as conn:
            pages = collect.load_pages(conn)
            self.locations = {r.id: r.name for r in conn.execute(select(db.locations))}
            rows = conn.execute(select(db.spaces).where(db.spaces.c.active)).all()
            self.features = {r.id: r.name for r in conn.execute(select(db.features))}
        self.pages = {p.category.id: p for p in pages}
        self.categories = {
            p.category.id: (p.category.location_id, p.category.name, p.category.is_seat_booking)
            for p in pages
        }
        self.spaces = {}
        for r in rows:
            if r.category_id not in self.categories:
                continue
            _, cat_name, is_seat = self.categories[r.category_id]
            self.spaces[r.id] = SpaceInfo(
                id=r.id,
                key=r.key,
                item_id=r.item_id,
                name=r.name,
                capacity=r.capacity,
                kind="seat" if is_seat else "room",
                location_id=r.location_id,
                location_name=self.locations.get(r.location_id, ""),
                category_id=r.category_id,
                category_name=cat_name,
                url=r.url,
                features=tuple(int(x) for x in r.filter_ids.split(",") if x),
            )
        self.loaded_at = time.monotonic()

    def space_ids_by_item(self, category_id: int) -> dict[int, int]:
        return {s.item_id: s.id for s in self.spaces.values() if s.category_id == category_id}


class AvailabilityService:
    def __init__(self, engine: Engine, client: AsyncLibCalClient | None = None):
        self.engine = engine
        self.catalogue = Catalogue(engine)
        self.client = client or AsyncLibCalClient()
        self._cache: dict[int, CategoryAvailability] = {}
        self._inflight: dict[int, asyncio.Task] = {}

    async def aclose(self) -> None:
        await self.client.aclose()

    async def categories(self, category_ids: list[int]) -> list[CategoryAvailability]:
        self.catalogue.refresh_if_stale()
        ids = [c for c in category_ids if c in self.catalogue.pages]
        return list(await asyncio.gather(*(self._category(c) for c in ids)))

    async def _category(self, category_id: int) -> CategoryAvailability:
        cached = self._cache.get(category_id)
        if cached and cached.source == "live" and db.utcnow() - cached.as_of < CACHE_TTL:
            return cached
        task = self._inflight.get(category_id)
        if task is None:
            task = asyncio.create_task(self._load(category_id))
            self._inflight[category_id] = task
            task.add_done_callback(lambda _: self._inflight.pop(category_id, None))
        return await task

    async def _load(self, category_id: int) -> CategoryAvailability:
        """Use another instance's recent fetch, or fetch ourselves if we win the lease."""
        shared = await asyncio.to_thread(self._read_shared, category_id)
        if shared and db.utcnow() - shared.as_of < CACHE_TTL:
            self._cache[category_id] = shared
            return shared
        claim = await asyncio.to_thread(self._claim, category_id)
        if claim == "won":
            return await self._fetch(category_id)
        if claim == "backoff":  # UCL failed moments ago: don't wait, use the collector's data
            return await asyncio.to_thread(self._stored, category_id, db.utcnow())
        # Another instance is fetching: wait briefly for its result.
        deadline = time.monotonic() + PEER_WAIT_S
        while time.monotonic() < deadline:
            await asyncio.sleep(0.4)
            shared = await asyncio.to_thread(self._read_shared, category_id)
            if shared and db.utcnow() - shared.as_of < CACHE_TTL:
                self._cache[category_id] = shared
                return shared
        now = db.utcnow()
        if shared and now - shared.as_of < SHARED_MAX_AGE:
            return shared
        return await asyncio.to_thread(self._stored, category_id, now)

    def _read_shared(self, category_id: int) -> CategoryAvailability | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(db.live_cache.c.fetched_at, db.live_cache.c.payload).where(
                    db.live_cache.c.category_id == category_id
                )
            ).first()
        if row is None or row.fetched_at is None or not row.payload:
            return None
        slots: dict[int, list[LiveSlot]] = {}
        for space_id, start, end, status in json.loads(row.payload):
            slots.setdefault(space_id, []).append(
                LiveSlot(datetime.fromtimestamp(start, UTC), datetime.fromtimestamp(end, UTC), status)
            )
        return CategoryAvailability(category_id, slots, row.fetched_at, "live")

    def _claim(self, category_id: int) -> str:
        """Try to take the fetch lease: "won", "busy" (another instance has it) or "backoff"."""
        now = db.utcnow()
        t = db.live_cache
        with self.engine.begin() as conn:
            res = conn.execute(
                t.update()
                .where(
                    t.c.category_id == category_id,
                    or_(t.c.lease_until.is_(None), t.c.lease_until < now),
                    or_(t.c.backoff_until.is_(None), t.c.backoff_until < now),
                )
                .values(lease_until=now + LEASE)
            )
            if res.rowcount == 1:
                return "won"
            row = conn.execute(select(t.c.backoff_until).where(t.c.category_id == category_id)).first()
            if row is not None:
                return "backoff" if row.backoff_until and row.backoff_until >= now else "busy"
            try:
                with conn.begin_nested():
                    conn.execute(t.insert().values(category_id=category_id, lease_until=now + LEASE))
                return "won"
            except IntegrityError:  # another instance inserted it first
                return "busy"

    def _store_shared(self, result: CategoryAvailability) -> None:
        payload = json.dumps(
            [
                [sid, int(s.start.timestamp()), int(s.end.timestamp()), s.status]
                for sid, sl in result.slots.items()
                for s in sl
            ],
            separators=(",", ":"),
        )
        with self.engine.begin() as conn:
            conn.execute(
                db.live_cache.update()
                .where(db.live_cache.c.category_id == result.category_id)
                .values(fetched_at=result.as_of, payload=payload, lease_until=None)
            )

    def _back_off(self, category_id: int) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                db.live_cache.update()
                .where(db.live_cache.c.category_id == category_id)
                .values(lease_until=None, backoff_until=db.utcnow() + FAILURE_BACKOFF)
            )

    async def _fetch(self, category_id: int) -> CategoryAvailability:
        page = self.catalogue.pages[category_id]
        now = db.utcnow()
        today = now.astimezone(collect.LONDON).date()
        try:
            raw = await self.client.availability(page, today, today + timedelta(days=collect.DAYS_AHEAD))
            by_item = self.catalogue.space_ids_by_item(category_id)
            slots: dict[int, list[LiveSlot]] = {}
            for s in raw:
                space_id = by_item.get(s.item_id)
                if space_id is None:
                    continue
                slots.setdefault(space_id, []).append(
                    LiveSlot(collect.local_to_utc(s.start), collect.local_to_utc(s.end), s.status)
                )
            for v in slots.values():
                v.sort(key=lambda x: x.start)
            result = CategoryAvailability(category_id, slots, now, "live")
        except Exception as e:  # noqa: BLE001 - degrade to stored data
            log.warning("live fetch for category %s failed (%s); using stored data", category_id, e)
            await asyncio.to_thread(self._back_off, category_id)
            result = await asyncio.to_thread(self._stored, category_id, now)
        else:
            await asyncio.to_thread(self._store_shared, result)
        self._cache[category_id] = result
        return result

    def _stored(self, category_id: int, now: datetime) -> CategoryAvailability:
        space_ids = [s.id for s in self.catalogue.spaces.values() if s.category_id == category_id]
        today_start = (
            now.astimezone(collect.LONDON)
            .replace(hour=0, minute=0, second=0, microsecond=0)
            .astimezone(db.UTC)
        )
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(db.slots.c.space_id, db.slots.c.start, db.slots.c.minutes, db.slots.c.status)
                .where(
                    db.slots.c.space_id.in_(space_ids),
                    db.slots.c.start >= today_start,
                    db.slots.c.status != "gone",
                )
                .order_by(db.slots.c.start)
            ).all()
            as_of = conn.execute(select(func.max(db.runs.c.started_at)).where(db.runs.c.ok)).scalar()
        slots: dict[int, list[LiveSlot]] = {}
        for r in rows:
            slots.setdefault(r.space_id, []).append(
                LiveSlot(r.start, r.start + timedelta(minutes=r.minutes), r.status)
            )
        return CategoryAvailability(category_id, slots, as_of or now, "stored")
