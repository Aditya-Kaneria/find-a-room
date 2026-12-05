from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from findaroom import collect, db
from findaroom.libcal import Category, CategoryPage, Location, Slot, Space

T0 = datetime(2026, 12, 7, 8, 0, tzinfo=UTC)  # 08:00 London (GMT in December)

ROOM = Space("e1", 1, 692, 5421, "Group Room 1", 6, "Group Study", "https://x/space/1")
PAGE = CategoryPage(
    category=Category(5421, 692, "Group Study", False),
    spaces=[ROOM],
    location_options=[Location(692, "Science Library")],
    category_options=[(5421, "Group Study")],
)


class FakeClient:
    """Stands in for LibCalClient; ``grid`` is what the next run will see."""

    def __init__(self):
        self.grid: dict[str, str] = {}  # local start "HH:MM" -> status
        self.fail = False
        self.request_count = 0

    def discover(self):
        return [PAGE]

    def availability(self, page, start, end):
        if self.fail:
            raise RuntimeError("boom")
        out = []
        for hhmm, status in self.grid.items():
            h, m = map(int, hhmm.split(":"))
            s = datetime(2026, 12, 7, h, m)
            e = s + timedelta(minutes=30)
            out.append(Slot(1, f"{s:%Y-%m-%d %H:%M:%S}", f"{e:%Y-%m-%d %H:%M:%S}", status))
        return out

    def close(self):
        pass


def slot_row(engine, hhmm):
    h, m = map(int, hhmm.split(":"))
    with engine.connect() as c:
        return c.execute(
            select(db.slots).where(db.slots.c.start == datetime(2026, 12, 7, h, m, tzinfo=UTC))
        ).one()


def changes(engine):
    with engine.connect() as c:
        return c.execute(select(db.slot_changes).order_by(db.slot_changes.c.id)).all()


def test_records_booking_with_its_time_window(engine):
    client = FakeClient()
    client.grid = {"10:00": "free", "10:30": "booked"}
    s1 = collect.run(engine, client, now=T0)
    assert s1.discovered and s1.new_slots == 2 and s1.changes == 0

    r = slot_row(engine, "10:30")
    assert r.first_status == "booked" and r.booked_at == T0 and r.free_until is None

    client.grid["10:00"] = "booked"
    t1 = T0 + timedelta(minutes=30)
    s2 = collect.run(engine, client, now=t1)
    assert not s2.discovered and s2.new_slots == 0 and s2.changes == 1

    r = slot_row(engine, "10:00")
    assert r.status == "booked" and r.booked_at == t1 and r.free_until == T0 and r.n_changes == 1
    (ch,) = changes(engine)
    assert (ch.old_status, ch.new_status, ch.prev_observed_at, ch.observed_at) == ("free", "booked", T0, t1)


def test_cancellation_keeps_first_booking_time(engine):
    client = FakeClient()
    client.grid = {"10:00": "free"}
    collect.run(engine, client, now=T0)
    client.grid["10:00"] = "booked"
    collect.run(engine, client, now=T0 + timedelta(minutes=30))
    client.grid["10:00"] = "free"
    collect.run(engine, client, now=T0 + timedelta(minutes=60))

    r = slot_row(engine, "10:00")
    assert r.status == "free"
    assert r.booked_at == T0 + timedelta(minutes=30) and r.free_until == T0
    assert [c.new_status for c in changes(engine)] == ["booked", "free"]


def test_ignores_past_slots_and_marks_vanished_ones_gone(engine):
    client = FakeClient()
    client.grid = {"07:30": "booked", "10:00": "free", "10:30": "free"}
    s = collect.run(engine, client, now=T0)
    assert s.new_slots == 2  # 07:30 already started

    del client.grid["10:30"]
    collect.run(engine, client, now=T0 + timedelta(minutes=30))
    assert slot_row(engine, "10:30").status == "gone"


def test_failed_category_changes_nothing(engine):
    client = FakeClient()
    client.grid = {"10:00": "free"}
    collect.run(engine, client, now=T0)

    client.fail = True
    s = collect.run(engine, client, now=T0 + timedelta(minutes=30))
    assert s.failed_categories == [5421]
    assert slot_row(engine, "10:00").status == "free"

    # The booking window for the next change must start at the last good run.
    client.fail = False
    client.grid["10:00"] = "booked"
    collect.run(engine, client, now=T0 + timedelta(minutes=60))
    assert slot_row(engine, "10:00").free_until == T0


def test_empty_grid_is_treated_as_failure_not_closure(engine):
    client = FakeClient()
    client.grid = {"10:00": "free"}
    collect.run(engine, client, now=T0)

    client.grid = {}
    s = collect.run(engine, client, now=T0 + timedelta(minutes=30))
    assert s.failed_categories == [5421]
    assert slot_row(engine, "10:00").status == "free"


def test_local_to_utc_handles_bst():
    assert collect.local_to_utc("2026-07-01 10:00:00") == datetime(2026, 7, 1, 9, 0, tzinfo=UTC)
    assert collect.local_to_utc("2026-12-01 10:00:00") == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def test_old_database_gets_new_columns(tmp_path):
    """A database made before polls.closed_at existed is upgraded in place."""
    from sqlalchemy import create_engine, inspect, text

    url = f"sqlite:///{tmp_path / 'old.db'}"
    old = create_engine(url)
    with old.begin() as conn:
        conn.execute(text("CREATE TABLE polls (id VARCHAR(16) PRIMARY KEY, title VARCHAR(80))"))
    old.dispose()
    engine = db.get_engine(url)
    assert "closed_at" in {c["name"] for c in inspect(engine).get_columns("polls")}
    db.get_engine(url)  # and running again is a no-op
