"""Find A Room HTTP API (FastAPI).

Run with ``uv run findaroom serve`` and open http://127.0.0.1:8000/docs for
interactive documentation.

Endpoints:
  GET /api/health                 collector freshness
  GET /api/locations              libraries with their categories
  GET /api/spaces                 rooms and seats, filterable
  GET /api/features               room features to filter by (whiteboard, screen, ...)
  GET /api/availability           one day's slots per space (live)
  GET /api/search                 free blocks for a group, across days (live)
  GET /api/insights               "book at least X ahead" per library
  GET /api/insights/curve         availability-vs-lead-time curve
  GET /api/insights/heatmap       how busy each weekday × hour is
  GET /api/insights/release       when new slots open
  GET /api/insights/accuracy      how well forecasts predicted unseen weeks
  GET /api/insights/forecast      advice for one date, time and group size

  POST   /api/polls                          create a group poll
  GET    /api/polls/{id}                     poll, answers, best times + rooms
  GET    /api/polls/{id}/preview             title and dates only, for link previews
  PATCH  /api/polls/{id}                     edit settings, close or reopen (X-Admin-Token)
  DELETE /api/polls/{id}                     delete the poll now (X-Admin-Token)
  POST   /api/polls/{id}/responses           add your availability
  PUT    /api/polls/{id}/responses/{rid}     edit it (X-Edit-Token)
  DELETE /api/polls/{id}/responses/{rid}     remove it (X-Edit-Token or X-Admin-Token)
  PUT    /api/polls/{id}/booking             record the booked room (X-Admin-Token)

Writes are rate limited per client (see ratelimit.py); polls expire
polls.RETENTION_DAYS after their last day.
"""

from __future__ import annotations

import os
import time as _time
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import db, forecast, insights, polls, ratelimit
from .collect import LONDON
from .libcal import booking_url
from .live import AvailabilityService, CategoryAvailability, SpaceInfo
from .search import find_blocks

Kind = Literal["room", "seat", "any"]

# --------------------------------------------------------------------------- models


class SpaceOut(BaseModel):
    id: int
    name: str
    capacity: int
    kind: str
    location_id: int
    location_name: str
    category_id: int
    category_name: str
    url: str
    features: list[int] = []


class FeatureOut(BaseModel):
    id: int
    name: str  # LibCal's full name
    label: str  # short, for filter chips
    rooms: int
    seats: int


class SlotOut(BaseModel):
    start: datetime
    end: datetime
    status: str


class SpaceDay(BaseModel):
    space: SpaceOut
    booking_url: str
    slots: list[SlotOut]
    free_minutes: int


class Freshness(BaseModel):
    as_of: datetime | None  # oldest data in the response
    source: Literal["live", "stored", "mixed", "none"]
    bookable_until: date | None  # last day UCL currently lets you book


class AvailabilityOut(Freshness):
    date: date
    spaces: list[SpaceDay]


class BlockOut(BaseModel):
    space: SpaceOut
    start: datetime
    end: datetime
    minutes: int
    booking_url: str


class SearchOut(Freshness):
    people: int
    minutes: int
    date_from: date
    date_to: date
    count: int
    results: list[BlockOut]


class CategoryOut(BaseModel):
    id: int
    name: str
    kind: str
    spaces: int


class LocationOut(BaseModel):
    id: int
    name: str
    rooms: int
    seats: int
    max_capacity: int
    categories: list[CategoryOut]


class HealthOut(BaseModel):
    ok: bool
    last_run: datetime | None
    last_run_ok: bool | None
    data_since: datetime | None
    spaces: int
    slots: int


class BandOut(BaseModel):
    slots: int
    booked_share: float | None
    book_by_hours: int | None
    advice: str


class InsightOut(BaseModel):
    location_id: int
    location_name: str
    kind: str
    slots: int  # finished slots in the history
    data_since: date | None
    period: str  # the academic period the advice is for (today's)
    period_label: str
    period_slots: int  # history from that period; 0 means it's borrowed from other periods
    booked_share: float | None
    book_by_hours: int | None
    advice: str
    by_band: dict[str, BandOut]
    cancel_share: float | None  # of booked slots, the share free again by the start
    release_days_ahead: int | None
    release_hour: int | None


class CurvePointOut(BaseModel):
    hours: int
    free_share: float | None  # estimated share still free this far ahead
    free_low: float | None  # pessimistic bound, which the advice uses
    sample: int


class CalibrationBin(BaseModel):
    lo: float
    hi: float
    predicted: float
    observed: float
    n: int


class AccuracyOut(BaseModel):
    weeks: int  # past weeks predicted without seeing them
    predictions: int | None = None
    brier: float | None = None
    baseline_brier: float | None = None
    skill: float | None = None
    calibration: list[CalibrationBin] = []
    computed_on: str | None = None


class ForecastOut(BaseModel):
    date: date
    period: str
    period_label: str
    book_by_hours: int | None
    advice: str
    free_now: float | None  # estimated chance a fitting room is still free if you book today
    opens_at: datetime | None  # when UCL is expected to open this day for booking


class HeatCellOut(BaseModel):
    weekday: int
    hour: int
    slots: int
    booked_share: float | None


# --------------------------------------------------------------------------- app

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = db.get_engine()
    state["engine"] = engine
    state["service"] = AvailabilityService(engine)
    yield
    await state["service"].aclose()
    engine.dispose()


app = FastAPI(
    title="Find A Room API",
    version="0.1.0",
    description="Unofficial availability, search and forecasts for UCL bookable study spaces.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "http://localhost:3000").split(","),
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)


def _service() -> AvailabilityService:
    return state["service"]


def _engine():
    return state["engine"]


_reads = ratelimit.ReadLimiter()


def limit_reads(request: Request) -> None:
    """Endpoints that can trigger a live fetch: a per-instance cap per client."""
    _reads.check(ratelimit.client_id(request))


def limit_writes(action: str):
    def dependency(request: Request) -> None:
        ratelimit.hit(_engine(), action, ratelimit.client_id(request))

    return Depends(dependency)


def _space_out(s: SpaceInfo) -> SpaceOut:
    return SpaceOut(
        id=s.id,
        name=s.name,
        capacity=s.capacity,
        kind=s.kind,
        location_id=s.location_id,
        location_name=s.location_name,
        category_id=s.category_id,
        category_name=s.category_name,
        url=s.url,
        features=list(s.features),
    )


# Short labels for LibCal's long filter names. Unknown ones fall back to the name
# without its bracketed note.
FEATURE_LABELS = {
    301: "Wheelchair accessible",
    302: "Charging",
    689: "Quiet",
    690: "Social",
    692: "Enclosed pod",
    694: "Monitor",
    724: "Soundproof",
    729: "Adjustable desk",
    780: "Whiteboard",
}
# Until the next discovery stores names, use the ones last seen on LibCal.
KNOWN_FEATURES = {
    301: "Wheelchair Accessible",
    302: "Laptop/Device Charging Available",
    689: "Quiet Study Seat/Space",
    690: "Social Study Seat/Space",
    692: "Enclosed Study Room/Pod (unlockable door; quiet - not soundproofed)",
    694: "Laptop Docking Station with Monitor (USB-C)",
    724: "Soundproof Space",
    729: "Height Adjustable Desk",
    780: "Whiteboard",
}


def feature_label(fid: int, name: str) -> str:
    return (
        FEATURE_LABELS.get(fid) or name.split(" (")[0].removesuffix(" Seat/Space").strip() or f"Feature {fid}"
    )


def _local(t: datetime) -> datetime:
    return t.astimezone(LONDON)


def _matching_spaces(
    location_id: list[int] | None, kind: Kind, min_capacity: int = 0, feature: list[int] | None = None
) -> dict[int, SpaceInfo]:
    cat = _service().catalogue
    cat.refresh_if_stale()
    need = set(feature or ())
    return {
        s.id: s
        for s in cat.spaces.values()
        if (not location_id or s.location_id in location_id)
        and (kind == "any" or s.kind == kind)
        and (s.kind == "seat" or s.capacity >= min_capacity)
        and need <= set(s.features)
    }


FEATURE_QUERY = Query(None, description="Only spaces with every one of these features (see /api/features)")


def _freshness(results: list[CategoryAvailability]) -> dict:
    if not results:
        return {"as_of": None, "source": "none", "bookable_until": None}
    sources = {r.source for r in results}
    last_day = max(
        (_local(s[-1].start).date() for r in results for s in r.slots.values() if s),
        default=None,
    )
    return {
        "as_of": _local(min(r.as_of for r in results)),
        "source": sources.pop() if len(sources) == 1 else "mixed",
        "bookable_until": last_day,
    }


async def _fetch(spaces: dict[int, SpaceInfo]) -> tuple[list[CategoryAvailability], dict[int, list]]:
    results = await _service().categories(sorted({s.category_id for s in spaces.values()}))
    slots = {sid: sl for r in results for sid, sl in r.slots.items() if sid in spaces}
    return results, slots


def _parse_hhmm(value: str | None, name: str) -> time | None:
    if not value:
        return None
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise HTTPException(422, f"{name} must be HH:MM") from None


# --------------------------------------------------------------------------- routes


@app.get("/api/health", response_model=HealthOut)
def health():
    with _engine().connect() as conn:
        last = conn.execute(select(db.runs).order_by(db.runs.c.started_at.desc()).limit(1)).first()
        since = conn.execute(select(func.min(db.runs.c.started_at)).where(db.runs.c.ok)).scalar()
        n_spaces = conn.execute(select(func.count()).select_from(db.spaces)).scalar()
        n_slots = conn.execute(select(func.count()).select_from(db.slots)).scalar()
    stale = last is None or db.utcnow() - last.started_at > timedelta(hours=2)
    return HealthOut(
        ok=not stale and bool(last and last.ok),
        last_run=_local(last.started_at) if last else None,
        last_run_ok=last.ok if last else None,
        data_since=_local(since) if since else None,
        spaces=n_spaces,
        slots=n_slots,
    )


@app.get("/api/locations", response_model=list[LocationOut])
def locations():
    cat = _service().catalogue
    cat.refresh_if_stale()
    out = []
    for lid, name in sorted(cat.locations.items(), key=lambda kv: kv[1]):
        spaces = [s for s in cat.spaces.values() if s.location_id == lid]
        if not spaces:
            continue
        cats = []
        for cid, (loc, cname, is_seat) in cat.categories.items():
            if loc != lid:
                continue
            n = sum(1 for s in spaces if s.category_id == cid)
            cats.append(CategoryOut(id=cid, name=cname, kind="seat" if is_seat else "room", spaces=n))
        rooms = [s for s in spaces if s.kind == "room"]
        out.append(
            LocationOut(
                id=lid,
                name=name,
                rooms=len(rooms),
                seats=len(spaces) - len(rooms),
                max_capacity=max((s.capacity for s in rooms), default=0),
                categories=sorted(cats, key=lambda c: (c.kind, c.name)),
            )
        )
    return out


@app.get("/api/spaces", response_model=list[SpaceOut])
def spaces(
    location_id: list[int] | None = Query(None),
    kind: Kind = "room",
    min_capacity: int = Query(0, ge=0),
    feature: list[int] | None = FEATURE_QUERY,
):
    found = _matching_spaces(location_id, kind, min_capacity, feature)
    return [_space_out(s) for s in sorted(found.values(), key=lambda s: (s.location_name, s.name))]


@app.get("/api/features", response_model=list[FeatureOut])
def features():
    cat = _service().catalogue
    cat.refresh_if_stale()
    counts: dict[int, list[int]] = {}
    for s in cat.spaces.values():
        for f in s.features:
            c = counts.setdefault(f, [0, 0])
            c[0 if s.kind == "room" else 1] += 1
    out = []
    for fid, (rooms, seats) in counts.items():
        name = cat.features.get(fid) or KNOWN_FEATURES.get(fid) or f"Feature {fid}"
        out.append(FeatureOut(id=fid, name=name, label=feature_label(fid, name), rooms=rooms, seats=seats))
    return sorted(out, key=lambda f: -(f.rooms + f.seats))


@app.get("/api/availability", response_model=AvailabilityOut, dependencies=[Depends(limit_reads)])
async def availability(
    day: date | None = Query(None, alias="date", description="Defaults to today (London)"),
    location_id: list[int] | None = Query(None),
    kind: Kind = "room",
    min_capacity: int = Query(0, ge=0),
    feature: list[int] | None = FEATURE_QUERY,
):
    day = day or db.utcnow().astimezone(LONDON).date()
    found = _matching_spaces(location_id, kind, min_capacity, feature)
    results, slots = await _fetch(found)
    rows = []
    for sid, space in found.items():
        today = [s for s in slots.get(sid, []) if _local(s.start).date() == day]
        if not today:
            continue
        rows.append(
            SpaceDay(
                space=_space_out(space),
                booking_url=booking_url(space.url, day),
                slots=[SlotOut(start=_local(s.start), end=_local(s.end), status=s.status) for s in today],
                free_minutes=sum(
                    int((s.end - s.start).total_seconds() // 60) for s in today if s.status == "free"
                ),
            )
        )
    rows.sort(key=lambda r: (r.space.location_name, r.space.name))
    return AvailabilityOut(date=day, spaces=rows, **_freshness(results))


@app.get("/api/search", response_model=SearchOut, dependencies=[Depends(limit_reads)])
async def search(
    people: int = Query(1, ge=1, le=30),
    minutes: int = Query(60, ge=30, le=12 * 60, multiple_of=30),
    date_from: date | None = None,
    date_to: date | None = None,
    earliest: str | None = Query(None, description="HH:MM, local"),
    latest: str | None = Query(None, description="HH:MM, local"),
    location_id: list[int] | None = Query(None),
    kind: Kind = "room",
    feature: list[int] | None = FEATURE_QUERY,
    limit: int = Query(200, ge=1, le=1000),
):
    now = db.utcnow()
    today = now.astimezone(LONDON).date()
    date_from = max(date_from or today, today)
    date_to = date_to or today + timedelta(days=14)
    if date_to < date_from:
        raise HTTPException(422, "date_to is before date_from")
    lo, hi = _parse_hhmm(earliest, "earliest"), _parse_hhmm(latest, "latest")
    if lo and hi and hi <= lo:
        raise HTTPException(422, "latest must be after earliest")

    found = _matching_spaces(location_id, kind, people, feature)
    results, slots = await _fetch(found)
    blocks = find_blocks(
        found,
        slots,
        people=people,
        minutes=minutes,
        date_from=date_from,
        date_to=date_to,
        earliest=lo,
        latest=hi,
        now=now,
    )
    return SearchOut(
        people=people,
        minutes=minutes,
        date_from=date_from,
        date_to=date_to,
        count=len(blocks),
        results=[
            BlockOut(
                space=_space_out(b.space),
                start=_local(b.start),
                end=_local(b.end),
                minutes=b.minutes,
                booking_url=booking_url(b.space.url, _local(b.start).date()),
            )
            for b in blocks[:limit]
        ],
        **_freshness(results),
    )


# -- insights (computed from the rolled-up history; cached briefly since they change slowly)

_INSIGHT_TTL_S = 600
_insight_cache: dict[tuple, tuple[float, object]] = {}


def _cached(key: tuple, compute):
    hit = _insight_cache.get(key)
    if hit and _time.monotonic() - hit[0] < _INSIGHT_TTL_S:
        return hit[1]
    value = compute()
    _insight_cache[key] = (_time.monotonic(), value)
    return value


def _today() -> date:
    return db.utcnow().astimezone(LONDON).date()


def _model(kind: str) -> tuple[forecast.Model, dict[int, date]]:
    """The fitted model for rooms or seats, and each library's first day of data."""

    def compute():
        with _engine().connect() as conn:
            cells = forecast.load_cells(conn, kind)
        first: dict[int, date] = {}
        for c in cells:
            if c.location_id not in first or c.day < first[c.location_id]:
                first[c.location_id] = c.day
        return forecast.Model(cells, _today() + timedelta(days=1)), first

    return _cached(("model", kind), compute)


def _curve_out(est: list[forecast.Estimate]) -> list[CurvePointOut]:
    return [
        CurvePointOut(
            hours=e.hours,
            free_share=e.free if e.known else None,
            free_low=e.free_low if e.known else None,
            sample=e.sample,
        )
        for e in est
    ]


@app.get("/api/insights", response_model=list[InsightOut])
def insights_summary(kind: Literal["room", "seat"] = "room"):
    def compute():
        cat = _service().catalogue
        cat.refresh_if_stale()
        model, first = _model(kind)
        today = _today()
        out = []
        with _engine().connect() as conn:
            for lid, name in sorted(cat.locations.items(), key=lambda kv: kv[1]):
                if not any(s.location_id == lid and s.kind == kind for s in cat.spaces.values()):
                    continue
                adv = forecast.advise(model, lid, today)
                totals = model.sums(lid)
                by_band = {}
                for band in insights.BANDS:
                    b = forecast.advise(model, lid, today, band=band)
                    if not model.band_slots(lid, band):  # e.g. a library closed at night
                        continue
                    band_sums = model.levels[(lid, adv.period, band)]
                    by_band[band] = BandOut(
                        slots=band_sums.slots,
                        booked_share=forecast.share(band_sums.booked, band_sums.slots),
                        book_by_hours=b.book_by_hours,
                        advice=b.advice,
                    )
                rel = forecast.release(conn, kind, [lid])
                out.append(
                    InsightOut(
                        location_id=lid,
                        location_name=name,
                        kind=kind,
                        slots=totals.slots,
                        data_since=first.get(lid),
                        period=adv.period,
                        period_label=adv.period_label,
                        period_slots=adv.period_slots,
                        booked_share=forecast.share(totals.booked, totals.slots),
                        book_by_hours=adv.book_by_hours,
                        advice=adv.advice,
                        by_band=by_band,
                        cancel_share=forecast.share(totals.cancelled, totals.booked),
                        release_days_ahead=rel["days_ahead"],
                        release_hour=rel["hour"],
                    )
                )
        return out

    return _cached(("summary", kind), compute)


@app.get("/api/insights/curve", response_model=list[CurvePointOut])
def insights_curve(
    location_id: list[int] | None = Query(None, description="One library; omit for all"),
    kind: Literal["room", "seat"] = "room",
    band: Literal["morning", "afternoon", "evening", "night"] | None = None,
    people: int | None = Query(None, ge=1, le=30),
):
    model, _ = _model(kind)
    lid = location_id[0] if location_id else None
    return _curve_out(forecast.advise(model, lid, _today(), band=band, people=people).curve)


@app.get("/api/insights/heatmap", response_model=list[HeatCellOut])
def insights_heatmap(
    location_id: list[int] | None = Query(None),
    kind: Literal["room", "seat"] = "room",
):
    def compute():
        with _engine().connect() as conn:
            return [HeatCellOut(**c) for c in forecast.heatmap(conn, kind, location_id)]

    return _cached(("heatmap", tuple(location_id or ()), kind), compute)


@app.get("/api/insights/release")
def insights_release(
    location_id: list[int] | None = Query(None),
    kind: Literal["room", "seat"] = "room",
):
    def compute():
        with _engine().connect() as conn:
            return forecast.release(conn, kind, location_id)

    return _cached(("release", tuple(location_id or ()), kind), compute)


@app.get("/api/insights/accuracy", response_model=AccuracyOut)
def insights_accuracy():
    """How well the forecasts predicted past weeks they hadn't seen (refreshed daily)."""
    with _engine().connect() as conn:
        return AccuracyOut(**forecast.load_backtest(conn))


def opens_at(day: date, rel: dict) -> datetime | None:
    """When UCL usually opens ``day`` for booking, from the observed release pattern."""
    if rel.get("days_ahead") is None or rel.get("hour") is None:
        return None
    opening_day = day - timedelta(days=rel["days_ahead"])
    return datetime.combine(opening_day, time(rel["hour"]), LONDON)


@app.get("/api/insights/forecast", response_model=ForecastOut)
def insights_forecast(
    day: date = Query(..., alias="date"),
    start: str = Query("12:00", description="HH:MM, local"),
    people: int = Query(1, ge=1, le=30),
    location_id: list[int] | None = Query(None, description="One library; omit for all"),
):
    """Advice for one specific situation, e.g. a poll's best time on a day that isn't open yet."""
    hhmm = _parse_hhmm(start, "start")
    model, _ = _model("room")
    lid = location_id[0] if location_id else None
    adv = forecast.advise(model, lid, day, band=insights.band_of(hhmm.hour), people=people)
    slot_start = datetime.combine(day, hhmm, LONDON)
    lead = (slot_start - db.utcnow()).total_seconds() / 3600
    free_now = None
    if lead >= 0:
        known = [e for e in adv.curve if e.known and e.hours <= lead]
        free_now = known[-1].free if known else None
    rel = _cached(("release", tuple(location_id or ()), "room"), lambda: _release_for(location_id))
    return ForecastOut(
        date=day,
        period=adv.period,
        period_label=adv.period_label,
        book_by_hours=adv.book_by_hours,
        advice=adv.advice,
        free_now=free_now,
        opens_at=opens_at(day, rel),
    )


def _release_for(location_id: list[int] | None) -> dict:
    with _engine().connect() as conn:
        return forecast.release(conn, "room", location_id)


# --------------------------------------------------------------------------- group polls

MAX_RESPONSES = 50


class PollIn(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    people: int = Field(ge=1, le=30)
    minutes: int = Field(ge=30, le=8 * 60, multiple_of=30)
    date_from: str
    date_to: str
    earliest: str = "09:00"
    latest: str = "21:00"
    location_ids: list[int] = Field(default_factory=list, max_length=50)


class PollCreated(BaseModel):
    id: str
    admin_token: str


class AnswerIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    available: list[str] = Field(default_factory=list, max_length=2000)


class AnswerOut(BaseModel):
    id: int
    name: str
    available: list[str]


class AnswerSaved(AnswerOut):
    edit_token: str | None = None  # only returned when the answer is created


class RoomOption(BaseModel):
    space: SpaceOut
    booking_url: str


class OptionOut(BaseModel):
    start: str
    end: str
    free: list[str]
    missing: list[str]
    bookable: bool
    room_count: int
    rooms: list[RoomOption]  # the best few, snuggest fit first


class BookingIn(BaseModel):
    space_id: int | None  # None clears the booking
    start: str | None = None
    end: str | None = None


class BookingOut(BaseModel):
    space: SpaceOut
    start: str
    end: str
    booking_url: str


class PollOut(Freshness):
    id: str
    title: str
    people: int
    minutes: int
    date_from: str
    date_to: str
    earliest: str
    latest: str
    location_ids: list[int]
    days: list[str]
    times: list[str]  # slot start times within each day, "HH:MM"
    answers: list[AnswerOut]
    options: list[OptionOut]
    rooms_free: dict[str, int]  # slot key -> fitting rooms free (bookable days only)
    booking: BookingOut | None
    expires_on: str  # the poll and its answers are deleted after this day
    closed: bool  # the creator stopped new answers


class PollPreview(BaseModel):
    """Just enough for a link preview; no live room lookups."""

    id: str
    title: str
    people: int
    minutes: int
    date_from: str
    date_to: str
    answers: int
    closed: bool


class PollEdit(BaseModel):
    """Any subset of the settings; omitted fields stay as they are."""

    title: str | None = Field(None, min_length=1, max_length=80)
    people: int | None = Field(None, ge=1, le=30)
    minutes: int | None = Field(None, ge=30, le=8 * 60, multiple_of=30)
    date_from: str | None = None
    date_to: str | None = None
    earliest: str | None = None
    latest: str | None = None
    location_ids: list[int] | None = Field(None, max_length=50)
    closed: bool | None = None


def _poll_row(conn, poll_id: str):
    row = conn.execute(select(db.polls).where(db.polls.c.id == poll_id)).first()
    if row is None:
        raise HTTPException(
            404,
            "No poll with that link. It may have been mistyped, or it expired "
            f"(polls are deleted {polls.RETENTION_DAYS} days after their last day).",
        )
    return row


def _require_admin(p, token: str | None) -> None:
    if not polls.token_matches(token, p.admin_token_hash):
        raise HTTPException(403, "Only the poll's creator can do that")


def _require_open(p) -> None:
    if p.closed_at is not None:
        raise HTTPException(409, "This poll is closed, so answers can't be added or changed")


def _clean_name(name: str) -> str:
    name = " ".join(name.split())
    if not name:
        raise HTTPException(422, "Please enter a name")
    return name


@app.post(
    "/api/polls", response_model=PollCreated, status_code=201, dependencies=[limit_writes("poll_create")]
)
def create_poll(body: PollIn):
    err = polls.validate_settings(body.date_from, body.date_to, body.earliest, body.latest, body.minutes)
    if err:
        raise HTTPException(422, err)
    token = polls.new_token()
    with _engine().begin() as conn:
        for _ in range(5):  # ids are random; retry on the (astronomically rare) clash
            poll_id = polls.new_id()
            if conn.execute(select(db.polls.c.id).where(db.polls.c.id == poll_id)).first() is None:
                break
        conn.execute(
            db.polls.insert().values(
                id=poll_id,
                title=" ".join(body.title.split()),
                people=body.people,
                minutes=body.minutes,
                date_from=body.date_from,
                date_to=body.date_to,
                earliest=body.earliest,
                latest=body.latest,
                location_ids=",".join(map(str, body.location_ids)),
                admin_token_hash=polls.hash_token(token),
                created_at=db.utcnow(),
            )
        )
    return PollCreated(id=poll_id, admin_token=token)


@app.get("/api/polls/{poll_id}", response_model=PollOut, dependencies=[Depends(limit_reads)])
async def get_poll(poll_id: str):
    with _engine().connect() as conn:
        p = _poll_row(conn, poll_id)
        rows = conn.execute(
            select(db.poll_responses)
            .where(db.poll_responses.c.poll_id == poll_id)
            .order_by(db.poll_responses.c.created_at)
        ).all()

    grid = polls.grid_keys(p.date_from, p.date_to, p.earliest, p.latest)
    answers = [
        AnswerOut(id=r.id, name=r.name, available=[k for k in r.available.split(",") if k]) for r in rows
    ]
    location_ids = [int(x) for x in p.location_ids.split(",") if x]

    found = _matching_spaces(location_ids or None, "room", p.people)
    results, slots = await _fetch(found)
    fresh = _freshness(results)
    bookable_until = fresh["bookable_until"].isoformat() if fresh["bookable_until"] else None
    free = polls.free_starts(slots)

    options = polls.best_options(
        grid,
        [(a.name, set(a.available)) for a in answers],
        p.minutes,
        free,
        bookable_until,
        now=db.utcnow(),
    )

    def room_options(opt: polls.Option) -> list[RoomOption]:
        rooms = sorted((found[i] for i in opt.room_ids), key=lambda s: (s.capacity, s.location_name, s.name))
        day = date.fromisoformat(opt.start[:10])
        return [RoomOption(space=_space_out(s), booking_url=booking_url(s.url, day)) for s in rooms[:3]]

    booking = None
    if p.booked_space_id and p.booked_start:
        cat = _service().catalogue
        cat.refresh_if_stale()
        space = cat.spaces.get(p.booked_space_id)
        if space:
            booking = BookingOut(
                space=_space_out(space),
                start=p.booked_start,
                end=p.booked_end or p.booked_start,
                booking_url=booking_url(space.url, date.fromisoformat(p.booked_start[:10])),
            )

    times = sorted({k[11:] for k in grid})
    return PollOut(
        id=p.id,
        title=p.title,
        people=p.people,
        minutes=p.minutes,
        date_from=p.date_from,
        date_to=p.date_to,
        earliest=p.earliest,
        latest=p.latest,
        location_ids=location_ids,
        days=sorted({k[:10] for k in grid}),
        times=times,
        answers=answers,
        options=[
            OptionOut(
                start=o.start,
                end=o.end,
                free=o.free,
                missing=o.missing,
                bookable=o.bookable,
                room_count=len(o.room_ids),
                rooms=room_options(o),
            )
            for o in options
        ],
        rooms_free=polls.rooms_free_by_slot(grid, free, bookable_until),
        booking=booking,
        expires_on=polls.expires_on(p.date_to),
        closed=p.closed_at is not None,
        **fresh,
    )


@app.get("/api/polls/{poll_id}/preview", response_model=PollPreview, dependencies=[Depends(limit_reads)])
def poll_preview(poll_id: str):
    with _engine().connect() as conn:
        p = _poll_row(conn, poll_id)
        n = conn.execute(
            select(func.count()).select_from(db.poll_responses).where(db.poll_responses.c.poll_id == poll_id)
        ).scalar()
    return PollPreview(
        id=p.id,
        title=p.title,
        people=p.people,
        minutes=p.minutes,
        date_from=p.date_from,
        date_to=p.date_to,
        answers=n,
        closed=p.closed_at is not None,
    )


@app.patch("/api/polls/{poll_id}", status_code=204, dependencies=[limit_writes("poll_edit")])
def edit_poll(poll_id: str, body: PollEdit, x_admin_token: str | None = Header(None)):
    """Change settings, or close/reopen. Answers outside a new date or time range are kept
    but ignored, so widening the range again brings them back."""
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        _require_admin(p, x_admin_token)
        given = body.model_dump(exclude_unset=True)
        values: dict = {}
        if "closed" in given and body.closed is not None:
            values["closed_at"] = (p.closed_at or db.utcnow()) if body.closed else None
        settings = {k: v for k, v in given.items() if k != "closed" and v is not None}
        if settings:
            merged = {c: getattr(p, c) for c in ("date_from", "date_to", "earliest", "latest", "minutes")}
            merged.update({k: v for k, v in settings.items() if k in merged})
            err = polls.validate_settings(
                merged["date_from"],
                merged["date_to"],
                merged["earliest"],
                merged["latest"],
                merged["minutes"],
            )
            if err:
                raise HTTPException(422, err)
            for k, v in settings.items():
                if k == "title":
                    values["title"] = " ".join(v.split())
                elif k == "location_ids":
                    values["location_ids"] = ",".join(map(str, v))
                else:
                    values[k] = v
        if values:
            conn.execute(db.polls.update().where(db.polls.c.id == poll_id).values(**values))
    return Response(status_code=204)


@app.delete("/api/polls/{poll_id}", status_code=204, dependencies=[limit_writes("poll_delete")])
def delete_poll(poll_id: str, x_admin_token: str | None = Header(None)):
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        _require_admin(p, x_admin_token)
        conn.execute(db.poll_responses.delete().where(db.poll_responses.c.poll_id == poll_id))
        conn.execute(db.polls.delete().where(db.polls.c.id == poll_id))
    return Response(status_code=204)


def _valid_keys(p, available: list[str]) -> str:
    grid = set(polls.grid_keys(p.date_from, p.date_to, p.earliest, p.latest))
    return ",".join(sorted({k for k in available if k in grid}))


@app.post(
    "/api/polls/{poll_id}/responses",
    response_model=AnswerSaved,
    status_code=201,
    dependencies=[limit_writes("answer_add")],
)
def add_answer(poll_id: str, body: AnswerIn):
    name = _clean_name(body.name)
    token = polls.new_token()
    now = db.utcnow()
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        _require_open(p)
        existing = (
            conn.execute(select(db.poll_responses.c.name).where(db.poll_responses.c.poll_id == poll_id))
            .scalars()
            .all()
        )
        if len(existing) >= MAX_RESPONSES:
            raise HTTPException(409, "This poll is full")
        taken = next((n for n in existing if n.casefold() == name.casefold()), None)
        if taken:
            raise HTTPException(
                409,
                f"Someone called {taken} has already answered. Use a different name, e.g. add an initial.",
            )
        available = _valid_keys(p, body.available)
        rid = conn.execute(
            db.poll_responses.insert().values(
                poll_id=poll_id,
                name=name,
                available=available,
                edit_token_hash=polls.hash_token(token),
                created_at=now,
                updated_at=now,
            )
        ).inserted_primary_key[0]
    return AnswerSaved(id=rid, name=name, available=[k for k in available.split(",") if k], edit_token=token)


def _answer_row(conn, poll_id: str, rid: int):
    row = conn.execute(
        select(db.poll_responses).where(db.poll_responses.c.id == rid, db.poll_responses.c.poll_id == poll_id)
    ).first()
    if row is None:
        raise HTTPException(404, "Answer not found")
    return row


@app.put(
    "/api/polls/{poll_id}/responses/{rid}",
    response_model=AnswerSaved,
    dependencies=[limit_writes("answer_edit")],
)
def edit_answer(poll_id: str, rid: int, body: AnswerIn, x_edit_token: str | None = Header(None)):
    name = _clean_name(body.name)
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        _require_open(p)
        row = _answer_row(conn, poll_id, rid)
        if not polls.token_matches(x_edit_token, row.edit_token_hash):
            raise HTTPException(403, "You can only edit your own answer")
        others = (
            conn.execute(
                select(db.poll_responses.c.name).where(
                    db.poll_responses.c.poll_id == poll_id, db.poll_responses.c.id != rid
                )
            )
            .scalars()
            .all()
        )
        if name.casefold() in {n.casefold() for n in others}:
            raise HTTPException(409, f"Someone else is already called {name}")
        available = _valid_keys(p, body.available)
        conn.execute(
            db.poll_responses.update()
            .where(db.poll_responses.c.id == rid)
            .values(name=name, available=available, updated_at=db.utcnow())
        )
    return AnswerSaved(id=rid, name=name, available=[k for k in available.split(",") if k])


@app.delete(
    "/api/polls/{poll_id}/responses/{rid}", status_code=204, dependencies=[limit_writes("answer_delete")]
)
def delete_answer(
    poll_id: str,
    rid: int,
    x_edit_token: str | None = Header(None),
    x_admin_token: str | None = Header(None),
):
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        row = _answer_row(conn, poll_id, rid)
        if not (
            polls.token_matches(x_edit_token, row.edit_token_hash)
            or polls.token_matches(x_admin_token, p.admin_token_hash)
        ):
            raise HTTPException(403, "Not allowed")
        conn.execute(db.poll_responses.delete().where(db.poll_responses.c.id == rid))
    return Response(status_code=204)


@app.put("/api/polls/{poll_id}/booking", status_code=204, dependencies=[limit_writes("booking")])
def set_booking(poll_id: str, body: BookingIn, x_admin_token: str | None = Header(None)):
    with _engine().begin() as conn:
        p = _poll_row(conn, poll_id)
        _require_admin(p, x_admin_token)
        if body.space_id is None:
            values = {"booked_space_id": None, "booked_start": None, "booked_end": None}
        else:
            grid = set(polls.grid_keys(p.date_from, p.date_to, p.earliest, p.latest))
            if body.start not in grid or not body.end or body.end <= body.start:
                raise HTTPException(422, "start must be a slot in the poll, and end after it")
            if conn.execute(select(db.spaces.c.id).where(db.spaces.c.id == body.space_id)).first() is None:
                raise HTTPException(422, "Unknown room")
            values = {"booked_space_id": body.space_id, "booked_start": body.start, "booked_end": body.end}
        conn.execute(db.polls.update().where(db.polls.c.id == poll_id).values(**values))
    return Response(status_code=204)
