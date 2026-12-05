"""Shared forecast helpers: the book-by rule, advice wording, time-of-day bands."""

from findaroom import insights
from findaroom.insights import CurvePoint, advice_text, book_by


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
