"""Group polls: when is everyone free, and is there a room then?

Pure logic, separate from the HTTP layer so it's easy to test.

A poll covers a grid of 30-minute slots: every day in [date_from, date_to],
from ``earliest`` to ``latest`` (London time). Each respondent marks the slots
they're free. A meeting of ``minutes`` needs a run of consecutive slots on one
day; the best options are the runs where the most people are free *and* a room
that fits the group is free for the whole run.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta

from .collect import LONDON
from .live import LiveSlot

SLOT = timedelta(minutes=30)
MAX_DAYS = 14
RETENTION_DAYS = 30  # polls and their answers are deleted this long after their last day


def expires_on(date_to: str) -> str:
    """The last day a poll is kept."""
    return (date.fromisoformat(date_to) + timedelta(days=RETENTION_DAYS)).isoformat()


ID_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i: easy to read aloud


def new_id(length: int = 10) -> str:
    return "".join(secrets.choice(ID_ALPHABET) for _ in range(length))


def new_token() -> str:
    return secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def token_matches(token: str | None, stored_hash: str) -> bool:
    return bool(token) and hmac.compare_digest(hash_token(token), stored_hash)


# --------------------------------------------------------------------------- grid


def parse_hhmm(value: str) -> int:
    """'14:30' -> 870 minutes. Accepts '24:00' as the end of the day."""
    if value == "24:00":
        return 24 * 60
    t = time.fromisoformat(value)
    return t.hour * 60 + t.minute


def grid_keys(date_from: str, date_to: str, earliest: str, latest: str) -> list[str]:
    """Every slot key in the poll, in order: 'YYYY-MM-DDTHH:MM' (London)."""
    d0, d1 = date.fromisoformat(date_from), date.fromisoformat(date_to)
    lo, hi = parse_hhmm(earliest), parse_hhmm(latest)
    keys = []
    d = d0
    while d <= d1:
        for m in range(lo, hi, 30):
            keys.append(f"{d.isoformat()}T{m // 60:02d}:{m % 60:02d}")
        d += timedelta(days=1)
    return keys


def key_to_utc(key: str) -> datetime:
    return datetime.fromisoformat(key).replace(tzinfo=LONDON).astimezone(UTC)


def utc_to_key(t: datetime) -> str:
    return t.astimezone(LONDON).strftime("%Y-%m-%dT%H:%M")


def validate_settings(date_from: str, date_to: str, earliest: str, latest: str, minutes: int) -> str | None:
    """Return an error message, or None if the poll settings make sense."""
    try:
        d0, d1 = date.fromisoformat(date_from), date.fromisoformat(date_to)
        lo, hi = parse_hhmm(earliest), parse_hhmm(latest)
    except ValueError:
        return "dates must be YYYY-MM-DD and times HH:MM"
    if d1 < d0:
        return "date_to is before date_from"
    if (d1 - d0).days >= MAX_DAYS:
        return f"a poll can cover at most {MAX_DAYS} days"
    if lo % 30 or hi % 30:
        return "times must be on the hour or half hour"
    if hi - lo < minutes:
        return "the daily time window is shorter than the meeting"
    return None


# --------------------------------------------------------------------------- overlap


@dataclass
class Option:
    start: str  # slot key
    end: str  # key of the slot after the last one (meeting end time)
    free: list[str]  # names of respondents free for the whole meeting
    missing: list[str]
    room_ids: list[int]  # rooms free for the whole meeting (empty if unknown)
    bookable: bool  # the day is inside UCL's current booking window
    score: tuple = field(default=(), repr=False)


def free_starts(slots_by_space: dict[int, list[LiveSlot]]) -> dict[int, set[str]]:
    """space id -> slot keys at which that space is free."""
    return {
        sid: {utc_to_key(s.start) for s in slots if s.status == "free"}
        for sid, slots in slots_by_space.items()
    }


def rooms_free_by_slot(
    grid: list[str], free: dict[int, set[str]], bookable_until: str | None
) -> dict[str, int]:
    """How many fitting rooms are free in each slot, for days UCL lets you book."""
    out = {}
    for k in grid:
        if bookable_until and k[:10] <= bookable_until:
            out[k] = sum(1 for keys in free.values() if k in keys)
    return out


def best_options(
    grid: list[str],
    responses: list[tuple[str, set[str]]],
    minutes: int,
    free: dict[int, set[str]],
    bookable_until: str | None,
    *,
    now: datetime,
    limit: int = 8,
) -> list[Option]:
    """The best distinct meeting times, most people first.

    Ranking: most people free, then times when a room is actually free, then
    more rooms (more choice), then sooner. Options are chosen greedily so they
    don't overlap each other on the same day: "Tue 14:00" and "Tue 14:30" are
    one option, not two.
    """
    n_slots = minutes // 30
    grid_set = set(grid)
    names = [n for n, _ in responses]
    candidates: list[Option] = []

    for k in grid:
        start = datetime.fromisoformat(k)
        window = [(start + SLOT * i).strftime("%Y-%m-%dT%H:%M") for i in range(n_slots)]
        if any(w not in grid_set or w[:10] != k[:10] for w in window):
            continue  # runs past the day's window
        if key_to_utc(k) < now:
            continue
        free_people = [n for n, avail in responses if all(w in avail for w in window)]
        bookable = bool(bookable_until) and k[:10] <= bookable_until
        rooms = [sid for sid, keys in free.items() if all(w in keys for w in window)] if bookable else []
        end = (start + SLOT * n_slots).strftime("%Y-%m-%dT%H:%M")
        opt = Option(
            start=k,
            end=end,
            free=free_people,
            missing=[n for n in names if n not in free_people],
            room_ids=rooms,
            bookable=bookable,
        )
        # A day not yet bookable might still get a room; one that's bookable with
        # no room free is the worst case.
        room_rank = 2 if rooms else (1 if not bookable else 0)
        opt.score = (-len(free_people), -room_rank, -len(rooms), k)
        candidates.append(opt)

    candidates.sort(key=lambda o: o.score)
    chosen: list[Option] = []
    for c in candidates:
        if not c.free:
            break  # nobody free: not an option
        if any(o.start[:10] == c.start[:10] and c.start < o.end and o.start < c.end for o in chosen):
            continue
        chosen.append(c)
        if len(chosen) >= limit:
            break
    return chosen
