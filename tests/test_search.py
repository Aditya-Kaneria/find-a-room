from datetime import UTC, date, datetime, time, timedelta

from findaroom.live import LiveSlot, SpaceInfo
from findaroom.search import find_blocks, free_runs

DAY = date(2026, 12, 7)  # December: London == UTC, which keeps the arithmetic readable
NOW = datetime(2026, 12, 7, 8, 10, tzinfo=UTC)


def space(id, capacity, kind="room"):
    return SpaceInfo(id, f"e{id}", id, f"Room {id}", capacity, kind, 1, "Lib", 1, "Group", "https://x")


def day_slots(pattern: str, start_hour=9, day=DAY):
    """'..##.' -> half-hour slots from start_hour: '.' free, '#' booked."""
    t0 = datetime(day.year, day.month, day.day, start_hour, tzinfo=UTC)
    return [
        LiveSlot(
            t0 + timedelta(minutes=30 * i),
            t0 + timedelta(minutes=30 * (i + 1)),
            "free" if c == "." else "booked",
        )
        for i, c in enumerate(pattern)
    ]


def blocks(spaces, slots, **kw):
    args = {"people": 4, "minutes": 60, "date_from": DAY, "date_to": DAY, "now": NOW} | kw
    return find_blocks({s.id: s for s in spaces}, slots, **args)


def test_free_runs_merges_adjacent_slots():
    runs = free_runs(day_slots("..#...#"))
    assert [(s.hour, s.minute, e.hour, e.minute) for s, e in runs] == [(9, 0, 10, 0), (10, 30, 12, 0)]


def test_finds_blocks_long_enough_only():
    found = blocks([space(1, 6)], {1: day_slots("..#.#....")}, minutes=90)
    assert [(b.start.hour, b.start.minute, b.minutes) for b in found] == [(11, 30, 120)]


def test_capacity_filter_and_snug_rooms_first():
    rooms = [space(1, 3), space(2, 12), space(3, 5)]
    slots = {i: day_slots("....") for i in (1, 2, 3)}
    found = blocks(rooms, slots, people=4)
    assert [b.space.id for b in found] == [3, 2]  # room 1 too small; 5-seat before 12-seat


def test_seats_ignore_group_size():
    found = blocks([space(1, 0, kind="seat")], {1: day_slots("....")}, people=4)
    assert len(found) == 1


def test_time_window_clips_blocks():
    found = blocks([space(1, 6)], {1: day_slots("." * 20)}, earliest=time(12), latest=time(14))
    assert [(b.start.hour, b.end.hour) for b in found] == [(12, 14)]


def test_slot_under_way_is_skipped():
    # It's 08:10: the 08:00 slot has started, so the block begins at 08:30.
    found = blocks([space(1, 6)], {1: day_slots("....", start_hour=8)})
    assert found[0].start == datetime(2026, 12, 7, 8, 30, tzinfo=UTC)


def test_overnight_runs_split_per_day():
    slots = day_slots("." * 8, start_hour=22)  # 22:00 Mon -> 02:00 Tue
    found = blocks([space(1, 6)], {1: slots}, date_to=DAY + timedelta(days=1))
    assert [(b.start.day, b.start.hour, b.minutes) for b in found] == [(7, 22, 120), (8, 0, 120)]
