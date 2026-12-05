"""Forecasts v2: rollup of raw slots, the shrinkage model, the backtest, and their API."""

import random
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import func, select
from test_api import client  # noqa: F401 - fixture

from findaroom import db, forecast, rollup, terms
from findaroom.collect import LONDON
from findaroom.forecast import LEADS, Cell, Model

START = datetime(2026, 12, 7, 14, tzinfo=UTC)  # a Monday in term time, 14:00 London


def setup_catalogue(engine, rooms=(("e1", 1, 4), ("e2", 2, 8))):
    with engine.begin() as c:
        c.execute(db.locations.insert().values(id=1, name="Lib"))
        c.execute(db.categories.insert().values(id=1, location_id=1, name="G", is_seat_booking=False))
        for key, sid, cap in rooms:
            c.execute(
                db.spaces.insert().values(
                    id=sid,
                    key=key,
                    item_id=sid,
                    location_id=1,
                    category_id=1,
                    name=key,
                    capacity=cap,
                    grouping="",
                    url="",
                    active=True,
                    first_seen_at=START - timedelta(days=30),
                    last_seen_at=START,
                )
            )


def add_slot(conn, space_id, start, watched_from, booked_lead=None, status=None):
    first_seen = start - timedelta(hours=watched_from)
    booked_at = start - timedelta(hours=booked_lead) if booked_lead is not None else None
    conn.execute(
        db.slots.insert().values(
            space_id=space_id,
            start=start,
            minutes=30,
            status=status or ("booked" if booked_at else "free"),
            first_seen_at=first_seen,
            first_status="free",
            booked_at=booked_at,
            last_changed_at=booked_at or first_seen,
            n_changes=0,
        )
    )


def stats(engine):
    with engine.connect() as c:
        return c.execute(select(db.slot_stats)).mappings().all()


# --------------------------------------------------------------------------- rollup


def test_rollup_counts_only_slots_watched_at_each_lead(engine):
    setup_catalogue(engine, rooms=[(f"e{i}", i, 4) for i in range(1, 81)])
    with engine.begin() as c:
        # 40 slots watched from 72h ahead: half booked 48h out, the rest never.
        for i in range(40):
            add_slot(c, i + 1, START, 72, 48 if i % 2 else None)
        # 40 more watched only from 10h ahead, all booked at first sight.
        for i in range(40, 80):
            add_slot(c, i + 1, START, 10, 10)
    rollup.rollup(engine, now=START + timedelta(hours=3))
    (row,) = stats(engine)
    assert (row["day"], row["hour"], row["slots"], row["booked"]) == ("2026-12-07", 14, 80, 60)
    assert (row["w_72"], row["f_72"]) == (40, 40)  # nobody had booked yet
    assert (row["w_24"], row["f_24"]) == (40, 20)  # the late-seen slots don't count this far out
    assert (row["w_0"], row["f_0"]) == (80, 20)


def test_rollup_runs_once_per_hour_and_waits_for_slots_to_settle(engine):
    setup_catalogue(engine)
    with engine.begin() as c:
        add_slot(c, 1, START, 24)
        add_slot(c, 1, START + timedelta(hours=5), 24)
    rollup.rollup(engine, now=START + timedelta(hours=3))
    rollup.rollup(engine, now=START + timedelta(hours=3, minutes=30))  # again: nothing new
    assert [r["slots"] for r in stats(engine)] == [1]  # the 19:00 slot hasn't settled yet
    rollup.rollup(engine, now=START + timedelta(hours=8))
    assert sorted(r["hour"] for r in stats(engine)) == [14, 19]


def test_rollup_counts_cancellations(engine):
    setup_catalogue(engine)
    with engine.begin() as c:
        add_slot(c, 1, START, 48, booked_lead=30, status="free")  # booked, then cancelled
        add_slot(c, 2, START, 48, booked_lead=30)
    rollup.rollup(engine, now=START + timedelta(hours=3))
    rows = stats(engine)  # one row per room size
    assert (sum(r["booked"] for r in rows), sum(r["cancelled"] for r in rows)) == (2, 1)


def test_rollup_prunes_old_raw_slots_but_keeps_stats(engine):
    setup_catalogue(engine)
    old = START - rollup.RAW_KEEP - timedelta(days=2)
    with engine.begin() as c:
        add_slot(c, 1, old, 24)
        add_slot(c, 1, START, 24)
        add_slot(c, 1, START + timedelta(days=2), 24)  # future: the collector still needs it
    r = rollup.rollup(engine, now=START + timedelta(hours=3))
    assert r.pruned_slots == 1
    with engine.connect() as c:
        assert c.execute(select(func.count()).select_from(db.slots)).scalar() == 2
    assert sum(row["slots"] for row in stats(engine)) == 2


def test_rollup_merges_the_repeated_hour_when_clocks_go_back(engine, monkeypatch):
    setup_catalogue(engine)
    monkeypatch.setattr(rollup, "CHUNK", timedelta(hours=1))  # force the two 01:00s into separate chunks
    first_one_am = datetime(2026, 10, 25, 0, 0, tzinfo=UTC)  # 01:00 BST
    second_one_am = datetime(2026, 10, 25, 1, 0, tzinfo=UTC)  # 01:00 GMT
    assert first_one_am.astimezone(LONDON).hour == second_one_am.astimezone(LONDON).hour == 1
    with engine.begin() as c:
        add_slot(c, 1, first_one_am, 24)
        add_slot(c, 1, second_one_am, 24)
    rollup.rollup(engine, now=second_one_am + timedelta(hours=5))
    (row,) = stats(engine)
    assert row["slots"] == 2


def test_release_times_ignore_slots_open_before_collection_began(engine):
    setup_catalogue(engine)
    with engine.begin() as c:
        c.execute(db.runs.insert().values(started_at=START - timedelta(days=10), ok=True))
        add_slot(c, 1, START - timedelta(days=6), 24 * 9)  # seen on the first run: no information
        for d in range(3):  # each day appears 3 days ahead, at 00:10 London
            day = (START - timedelta(days=d)).astimezone(LONDON).date()
            seen = datetime.combine(day - timedelta(days=3), datetime.min.time(), LONDON) + timedelta(
                minutes=10
            )
            for space in (1, 2):
                for half in range(20):
                    start = datetime.combine(day, datetime.min.time(), LONDON) + timedelta(
                        hours=9, minutes=30 * half
                    )
                    add_slot(c, space, start.astimezone(UTC), (start - seen).total_seconds() / 3600)
    rollup.rollup(engine, now=START + timedelta(days=1))
    with engine.connect() as c:
        rel = forecast.release(c)
    assert (rel["days_ahead"], rel["hour"], rel["slots"]) == (3, 0, 120)


# --------------------------------------------------------------------------- the model


def cell(day, free_share, n=100, location=1, band="afternoon", cap=0, watched_to=72):
    """n slots watched from `watched_to` hours ahead, `free_share` of them free at every lead."""
    w = [n if h <= watched_to else 0 for h in LEADS]
    f = [round(x * free_share) for x in w]
    return Cell(day, location, band, cap, n, n - round(n * free_share), 0, w, f)


def lead(est, h):
    return next(e for e in est if e.hours == h)


TERM_DAY = date(2026, 12, 7)  # Monday, term time
HOLIDAY_DAY = date(2027, 7, 5)  # Monday, summer vacation


def test_a_well_measured_library_speaks_for_itself():
    cells = [cell(TERM_DAY - timedelta(days=d), 0.2) for d in range(1, 15)]
    model = Model(cells, TERM_DAY)
    est = model.estimate(1, "term", "afternoon", "weekday")
    assert lead(est, 24).free == pytest.approx(0.2, abs=0.02)
    assert lead(est, 24).known


def test_a_thin_cell_leans_on_its_library():
    # Lots of afternoon data (20% free) and two evening slots that were both free.
    cells = [cell(TERM_DAY - timedelta(days=d), 0.2) for d in range(1, 15)]
    cells.append(cell(TERM_DAY - timedelta(days=1), 1.0, n=2, band="evening"))
    est = Model(cells, TERM_DAY).estimate(1, "term", "evening", "weekday")
    assert lead(est, 24).free < 0.4  # two lucky slots don't make the evening look empty


def test_recent_weeks_count_more():
    old = [cell(TERM_DAY - timedelta(days=d), 0.9) for d in range(60, 70)]
    recent = [cell(TERM_DAY - timedelta(days=d), 0.2) for d in range(1, 11)]
    est = Model(old + recent, TERM_DAY).estimate(1)
    assert lead(est, 24).free < 0.35


def test_holidays_and_term_get_different_advice():
    term = [cell(date(2026, 12, 1) + timedelta(days=d), 0.15) for d in range(14)]  # busy
    hols = [cell(date(2026, 12, 19) + timedelta(days=d), 0.95) for d in range(4)]  # quiet
    model = Model(term + hols, date(2026, 12, 23))
    assert terms.period_of(date(2026, 12, 22)) == "vacation"
    in_term = forecast.advise(model, 1, date(2026, 12, 7))
    in_hols = forecast.advise(model, 1, date(2026, 12, 22))
    assert in_term.book_by_hours == -1  # book as soon as slots open
    assert in_hols.book_by_hours == 0  # fine on the day
    assert in_hols.period_label == "Holidays" and in_hols.period_slots > 0


def test_advice_uses_the_pessimistic_bound():
    # Just over half free, from few slots: the estimate is ~55% but the bound isn't safe.
    cells = [cell(TERM_DAY - timedelta(days=1), 0.56, n=40)]
    est = Model(cells, TERM_DAY).estimate(1, "term")
    e = lead(est, 24)
    assert e.free > 0.5 > e.free_low
    assert forecast.book_by_hours(est) == -1


def test_not_enough_data_says_so():
    est = Model([cell(TERM_DAY - timedelta(days=1), 0.5, n=5)], TERM_DAY).estimate(1)
    assert not any(e.known for e in est)
    assert forecast.book_by_hours(est) is None


def test_group_size_uses_rooms_that_fit():
    small_busy = [cell(TERM_DAY - timedelta(days=d), 0.1, cap=0) for d in range(1, 15)]
    big_free = [cell(TERM_DAY - timedelta(days=d), 0.9, cap=2) for d in range(1, 15)]
    model = Model(small_busy + big_free, TERM_DAY)
    for_two = forecast.advise(model, 1, TERM_DAY, band="afternoon", people=2)
    for_ten = forecast.advise(model, 1, TERM_DAY, band="afternoon", people=10)
    assert lead(for_ten.curve, 24).free > 0.8 > lead(for_two.curve, 24).free


# --------------------------------------------------------------------------- backtest


def synthetic_history(days=56, seed=3):
    """Two libraries with very different demand, plus noise."""
    rng = random.Random(seed)
    cells = []
    for d in range(days):
        day = TERM_DAY - timedelta(days=days - d)
        for loc, base in ((1, 0.2), (2, 0.8)):
            for band in ("morning", "afternoon"):
                p = min(max(base + rng.uniform(-0.1, 0.1) + (0.1 if band == "morning" else 0), 0), 1)
                n = 40
                w = [n if h <= 72 else 0 for h in LEADS]
                f = [sum(rng.random() < p for _ in range(x)) for x in w]
                cells.append(Cell(day, loc, band, 0, n, n - f[0], 0, w, f))
    return cells


def test_backtest_beats_the_baseline_and_is_calibrated():
    result = forecast.backtest(synthetic_history(), TERM_DAY)
    assert result["weeks"] >= 5
    assert result["skill"] > 0.3  # knowing the library matters a lot here
    for b in result["calibration"]:
        if b["n"] > 500:
            assert abs(b["predicted"] - b["observed"]) < 0.1


def test_backtest_needs_history():
    assert forecast.backtest([], TERM_DAY) == {"weeks": 0}
    assert forecast.backtest(synthetic_history(days=10), TERM_DAY)["weeks"] == 0


def test_backtest_is_stored_for_the_api(engine):
    setup_catalogue(engine)
    result = forecast.store_backtest(engine, TERM_DAY)
    with engine.connect() as c:
        assert forecast.load_backtest(c) == result


# --------------------------------------------------------------------------- API


def test_api_insights_and_forecast(client):  # noqa: F811
    from findaroom import api

    engine = api.state["engine"]
    today = db.utcnow().astimezone(LONDON).date()
    rows = []
    for d in range(1, 22):
        day = today - timedelta(days=d)
        for hour in (10, 14):
            row = {
                "day": day.isoformat(), "hour": hour, "category_id": 5421, "capacity": 4, "location_id": 692,
                "is_seat": False, "slots": 40, "booked": 36, "cancelled": 4,
            }  # fmt: skip
            row.update({f"w_{h}": 40 if h <= 96 else 0 for h in LEADS})
            row.update({f"f_{h}": 4 if h <= 96 else 0 for h in LEADS})
            rows.append(row)
    with engine.begin() as c:
        c.execute(db.slot_stats.insert(), rows)

    (lib,) = client.get("/api/insights").json()
    assert lib["period"] == terms.period_of(today) and lib["period_label"]
    assert lib["advice"] == "Book as soon as slots open"
    assert lib["booked_share"] == pytest.approx(0.9)
    assert lib["cancel_share"] == pytest.approx(4 / 36)

    curve = client.get("/api/insights/curve", params={"location_id": 692, "people": 4}).json()
    assert {p["hours"] for p in curve} == set(LEADS)
    p24 = next(p for p in curve if p["hours"] == 24)
    assert p24["free_low"] <= p24["free_share"] < 0.2

    f = client.get(
        "/api/insights/forecast",
        params={"date": (today + timedelta(days=9)).isoformat(), "start": "14:00", "people": 4},
    ).json()
    assert f["advice"] == "Book as soon as slots open" and f["opens_at"] is None  # no release data yet

    assert client.get("/api/insights/accuracy").json()["weeks"] == 0
