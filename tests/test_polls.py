from datetime import UTC, datetime

from findaroom import polls

NOW = datetime(2026, 12, 7, 6, 0, tzinfo=UTC)
GRID = polls.grid_keys("2026-12-07", "2026-12-08", "09:00", "13:00")  # 8 slots a day


def keys(day: str, *hhmm: str) -> set[str]:
    return {f"{day}T{t}" for t in hhmm}


def test_grid_keys():
    assert len(GRID) == 16
    assert GRID[0] == "2026-12-07T09:00" and GRID[7] == "2026-12-07T12:30" and GRID[8] == "2026-12-08T09:00"


def test_validate_settings():
    assert polls.validate_settings("2026-12-07", "2026-12-08", "09:00", "17:00", 120) is None
    assert "before" in polls.validate_settings("2026-12-08", "2026-12-07", "09:00", "17:00", 60)
    assert "14 days" in polls.validate_settings("2026-12-01", "2026-12-20", "09:00", "17:00", 60)
    assert "half hour" in polls.validate_settings("2026-12-07", "2026-12-07", "09:15", "17:00", 60)
    assert "shorter" in polls.validate_settings("2026-12-07", "2026-12-07", "09:00", "10:00", 120)


def test_tokens():
    t = polls.new_token()
    assert polls.token_matches(t, polls.hash_token(t))
    assert not polls.token_matches("nope", polls.hash_token(t))
    assert not polls.token_matches(None, polls.hash_token(t))


def test_best_options_prefer_everyone_then_rooms():
    d = "2026-12-07"
    responses = [
        ("Ana", keys(d, "09:00", "09:30", "10:00", "10:30", "11:00", "11:30")),
        ("Ben", keys(d, "10:00", "10:30", "11:00", "11:30")),
        ("Cy", keys(d, "11:00", "11:30", "12:00")),
    ]
    # One room, free 11:00-12:30 only.
    free = {1: keys(d, "11:00", "11:30", "12:00")}
    opts = polls.best_options(GRID, responses, 60, free, "2026-12-08", now=NOW)

    best = opts[0]
    assert (best.start, best.end) == (f"{d}T11:00", f"{d}T12:00")
    assert best.free == ["Ana", "Ben", "Cy"] and best.missing == [] and best.room_ids == [1]
    # 10:00 (Ana + Ben) comes next; it overlaps nothing chosen so far.
    assert opts[1].start == f"{d}T10:00" and opts[1].free == ["Ana", "Ben"] and opts[1].room_ids == []


def test_options_do_not_overlap_and_stay_within_a_day():
    d = "2026-12-07"
    everyone = {k for k in GRID if k.startswith(d)}
    opts = polls.best_options(GRID, [("Ana", everyone)], 120, {}, None, now=NOW)
    starts = [o.start for o in opts]
    assert starts == [f"{d}T09:00", f"{d}T11:00"]  # 09:30 etc. overlap 09:00; 12:00 would run past 13:00


def test_days_outside_booking_window_are_not_bookable():
    d2 = "2026-12-08"
    opts = polls.best_options(
        GRID,
        [("Ana", keys(d2, "09:00", "09:30"))],
        60,
        {1: keys(d2, "09:00", "09:30")},
        "2026-12-07",
        now=NOW,
    )
    assert opts[0].bookable is False and opts[0].room_ids == []


def test_past_slots_are_skipped():
    later = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)
    d = "2026-12-07"
    opts = polls.best_options(
        GRID, [("Ana", keys(d, "09:00", "09:30", "10:00", "10:30"))], 60, {}, None, now=later
    )
    assert [o.start for o in opts] == [f"{d}T10:00"]


def test_rooms_free_by_slot():
    d = "2026-12-07"
    free = {1: keys(d, "09:00"), 2: keys(d, "09:00", "09:30")}
    counts = polls.rooms_free_by_slot(GRID, free, "2026-12-07")
    assert counts[f"{d}T09:00"] == 2 and counts[f"{d}T09:30"] == 1 and counts[f"{d}T10:00"] == 0
    assert "2026-12-08T09:00" not in counts  # not bookable yet: unknown, not zero
