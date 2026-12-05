"""Find free blocks of time: "a room for 5 people, 2 hours, sometime this week".

Pure functions over already-fetched slots, so they're easy to test.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from .collect import LONDON
from .live import LiveSlot, SpaceInfo


@dataclass(frozen=True)
class FreeBlock:
    space: SpaceInfo
    start: datetime  # UTC
    end: datetime

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60)


def free_runs(slots: Iterable[LiveSlot]) -> list[tuple[datetime, datetime]]:
    """Merge back-to-back free slots into (start, end) runs. ``slots`` must be sorted."""
    runs: list[tuple[datetime, datetime]] = []
    for s in slots:
        if s.status != "free":
            continue
        if runs and runs[-1][1] == s.start:
            runs[-1] = (runs[-1][0], s.end)
        else:
            runs.append((s.start, s.end))
    return runs


def _clip_to_days(
    start: datetime,
    end: datetime,
    date_from: date,
    date_to: date,
    earliest: time | None,
    latest: time | None,
) -> list[tuple[datetime, datetime]]:
    """Cut a run into the parts inside [earliest, latest] on each day in [date_from, date_to]."""
    out = []
    day = max(date_from, start.astimezone(LONDON).date())
    last = min(date_to, end.astimezone(LONDON).date())
    while day <= last:
        lo = datetime.combine(day, earliest or time(0), LONDON)
        hi = (
            datetime.combine(day, latest, LONDON)
            if latest
            else datetime.combine(day + timedelta(days=1), time(0), LONDON)
        )
        s, e = max(start, lo), min(end, hi)
        if s < e:
            out.append((s, e))
        day += timedelta(days=1)
    return out


def find_blocks(
    spaces: dict[int, SpaceInfo],
    slots_by_space: dict[int, list[LiveSlot]],
    *,
    people: int,
    minutes: int,
    date_from: date,
    date_to: date,
    earliest: time | None = None,
    latest: time | None = None,
    now: datetime,
) -> list[FreeBlock]:
    """Every free stretch of at least ``minutes`` in a space that fits ``people``.

    Blocks are reported whole ("free 14:00–17:30") rather than as every
    possible start time; the user picks where their meeting goes inside it.
    Sorted by start, then by how snugly the room fits the group, then by length.
    """
    need = timedelta(minutes=minutes)
    blocks: list[FreeBlock] = []
    for space_id, slots in slots_by_space.items():
        space = spaces.get(space_id)
        if space is None or (space.kind == "room" and space.capacity < people):
            continue
        for start, end in free_runs(slots):
            start = max(start, _next_half_hour(now))
            if end - start < need:
                continue
            for s, e in _clip_to_days(start, end, date_from, date_to, earliest, latest):
                if e - s >= need:
                    blocks.append(FreeBlock(space, s, e))

    blocks.sort(key=lambda b: (b.start, b.space.capacity - people, -b.minutes, b.space.name))
    return blocks


def _next_half_hour(now: datetime) -> datetime:
    """Slots start on the half hour; one already under way can't be booked from its start."""
    base = now.replace(minute=0, second=0, microsecond=0)
    for m in (0, 30, 60):
        t = base + timedelta(minutes=m)
        if t >= now:
            return t
    return base + timedelta(minutes=60)
