"""Up-to-date availability for the API.

The collector's data can be up to 30 minutes old, which is too stale for "can
I book this room right now?". So the API fetches LibCal itself, on demand:

* One request per category covers its whole booking window, and the result is
  cached for ``CACHE_TTL``. Nobody using the site means no requests to UCL;
  many people using it still means at most one request per category per TTL.
* Concurrent requests for the same category share one fetch.
* If LibCal can't be reached, it falls back to what the collector last stored.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.engine import Engine

from . import collect, db
from .libcal import AsyncLibCalClient, CategoryPage

log = logging.getLogger(__name__)

CACHE_TTL = timedelta(minutes=3)
CATALOGUE_TTL = timedelta(hours=1)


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

    def refresh_if_stale(self) -> None:
        if time.monotonic() - self.loaded_at < CATALOGUE_TTL.total_seconds() and self.spaces:
            return
        with self.engine.connect() as conn:
            pages = collect.load_pages(conn)
            self.locations = {r.id: r.name for r in conn.execute(select(db.locations))}
            rows = conn.execute(select(db.spaces).where(db.spaces.c.active)).all()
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
            task = asyncio.create_task(self._fetch(category_id))
            self._inflight[category_id] = task
            task.add_done_callback(lambda _: self._inflight.pop(category_id, None))
        return await task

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
            result = self._stored(category_id, now)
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
