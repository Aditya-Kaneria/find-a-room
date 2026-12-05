from datetime import UTC, datetime, timedelta

from findaroom import insights
from findaroom.collect import LONDON
from findaroom.insights import CurvePoint, Observed, advice_text, availability_curve, book_by

START = datetime(2026, 12, 7, 14, tzinfo=UTC)


def obs(watched_from: float, booked_lead: float | None) -> Observed:
    return Observed(1, 1, START.astimezone(LONDON), watched_from, booked_lead, START)


def test_curve_counts_only_slots_watched_at_that_lead():
    # 40 slots watched from 72h ahead: half booked 48h out, the rest never.
    # 40 more watched only from 10h ahead, all booked at first sight.
    data = [obs(72, 48 if i % 2 else None) for i in range(40)] + [obs(10, 10) for _ in range(40)]
    curve = {p.hours: p for p in availability_curve(data, [0, 24, 60, 72])}

    assert curve[72].sample == 40 and curve[72].free_share == 1.0  # nobody had booked yet
    assert curve[60].free_share == 1.0
    assert curve[24].free_share == 0.5  # the late-seen slots don't count this far out
    assert curve[0].sample == 80 and curve[0].free_share == 0.25  # 20 free of 80


def test_curve_hides_small_samples():
    (p,) = availability_curve([obs(10, None)] * 5, [0])
    assert p.free_share is None and p.sample == 5


def test_book_by_stops_at_first_unsafe_point_from_the_far_end():
    curve = [CurvePoint(0, 0.2, 99), CurvePoint(6, 0.6, 99), CurvePoint(24, 0.4, 99), CurvePoint(48, 0.8, 99)]
    assert book_by(curve) == 48  # the noisy 0.6 at 6h doesn't count
    assert book_by([CurvePoint(0, 0.9, 99), CurvePoint(24, 0.95, 99)]) == 0
    assert book_by([CurvePoint(0, 0.1, 99), CurvePoint(24, 0.3, 99)]) == -1
    assert book_by([CurvePoint(0, None, 3)]) is None


def test_advice_text():
    assert advice_text(None) == "Not enough data yet"
    assert advice_text(-1) == "Book as soon as slots open"
    assert advice_text(0) == "Usually free on the day"
    assert advice_text(1) == "Book at least 1 hour ahead"
    assert advice_text(6) == "Book at least 6 hours ahead"
    assert advice_text(30) == "Book at least 30 hours ahead"
    assert advice_text(54) == "Book at least 3 days ahead"  # rounds up, never down
    assert advice_text(24) == "Book at least 1 day ahead"
    assert advice_text(72) == "Book at least 3 days ahead"


def test_bands():
    assert insights.band_of(9) == "morning"
    assert insights.band_of(13) == "afternoon"
    assert insights.band_of(19) == "evening"
    assert insights.band_of(23) == "night" and insights.band_of(3) == "night"


def test_heatmap_cells():
    data = [obs(10, 5)] * 8 + [obs(10, None)] * 2
    (cell,) = insights.heatmap(data)
    assert (cell["weekday"], cell["hour"], cell["slots"], cell["booked_share"]) == (0, 14, 10, 0.8)


def test_lead_time_from_database(tmp_path):
    """End to end: collector rows -> load_observed -> curve."""
    from findaroom import db

    engine = db.get_engine("sqlite://")
    t0 = START - timedelta(hours=48)
    with engine.begin() as c:
        c.execute(db.locations.insert().values(id=1, name="Lib"))
        c.execute(db.categories.insert().values(id=1, location_id=1, name="G", is_seat_booking=False))
        c.execute(
            db.spaces.insert().values(
                id=1,
                key="e1",
                item_id=1,
                location_id=1,
                category_id=1,
                name="R",
                capacity=6,
                grouping="",
                url="",
                first_seen_at=t0,
                last_seen_at=t0,
            )
        )
        c.execute(
            db.slots.insert().values(
                space_id=1,
                start=START,
                minutes=30,
                status="booked",
                first_seen_at=t0,
                first_status="free",
                booked_at=START - timedelta(hours=6),
                free_until=START - timedelta(hours=6, minutes=30),
                last_changed_at=t0,
                n_changes=1,
            )
        )
    with engine.connect() as c:
        (o,) = insights.load_observed(c, START + timedelta(hours=1))
        assert o.watched_from == 48 and o.booked_lead == 6
        assert insights.load_observed(c, START - timedelta(hours=1)) == []  # not past yet
        assert insights.load_observed(c, START + timedelta(hours=1), kind="seat") == []
