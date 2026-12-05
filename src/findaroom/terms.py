"""UCL's academic calendar, so forecasts can tell term time from the holidays.

Study rooms behave very differently in teaching weeks, reading weeks, the
assessment-heavy third term and the vacations. Forecasts use the period a day
falls in as one of their dimensions.

Source: https://www.ucl.ac.uk/study/current-students/life-ucl/term-dates-and-closures
(read December 2026). **Update once a year** when UCL publishes the next
academic year; days outside the listed years count as ``unknown`` and simply
borrow from all periods.
"""

from __future__ import annotations

from datetime import date, timedelta

# (first day, last day, term number)
TERMS: list[tuple[date, date, int]] = [
    (date(2026, 9, 28), date(2026, 12, 18), 1),
    (date(2027, 1, 11), date(2027, 3, 25), 2),
    (date(2027, 4, 26), date(2027, 6, 11), 3),
    (date(2027, 9, 27), date(2027, 12, 17), 1),
    (date(2028, 1, 10), date(2028, 3, 24), 2),
    (date(2028, 4, 24), date(2028, 6, 9), 3),
]

# The Monday each College Reading Week starts.
READING_WEEKS: list[date] = [date(2026, 11, 9), date(2027, 2, 15), date(2027, 11, 8), date(2028, 2, 14)]

# Whole days UCL is closed (Christmas, Easter). The 2027-28 closures aren't
# published yet; they then fall under "vacation", which is close enough.
CLOSURES: list[tuple[date, date]] = [
    (date(2026, 12, 24), date(2027, 1, 3)),
    (date(2027, 3, 26), date(2027, 3, 31)),
]

# Days covered by the calendar above: anything outside is "unknown".
COVERED = (date(2026, 9, 1), date(2028, 9, 24))

PERIODS = ("term", "reading_week", "exam_term", "vacation", "closure", "unknown")
LABELS = {
    "term": "Term time",
    "reading_week": "Reading week",
    "exam_term": "Third term (exams)",
    "vacation": "Holidays",
    "closure": "UCL closure",
    "unknown": "All periods",
}


def period_of(day: date) -> str:
    """Which part of the academic year a day is in."""
    if not COVERED[0] <= day <= COVERED[1]:
        return "unknown"
    if any(a <= day <= b for a, b in CLOSURES):
        return "closure"
    for first, last, number in TERMS:
        if first <= day <= last:
            if any(m <= day < m + timedelta(days=7) for m in READING_WEEKS):
                return "reading_week"
            return "exam_term" if number == 3 else "term"
    return "vacation"
