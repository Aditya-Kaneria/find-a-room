"""Housekeeping after each collector run.

Rolls finished slots up into forecast statistics (and prunes old raw slots),
refreshes the forecast backtest once a day, and deletes expired polls and old
rate-limit counters.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.engine import Engine

from . import db, forecast, polls, ratelimit, rollup
from .collect import LONDON

log = logging.getLogger(__name__)


@dataclass
class Pruned:
    polls: int = 0
    answers: int = 0
    rate_counters: int = 0
    rolled_up_slots: int = 0
    raw_slots_deleted: int = 0
    backtest_weeks: int | None = None  # None: not refreshed this run


def prune_polls(engine: Engine) -> tuple[int, int]:
    """Delete polls whose last day was more than RETENTION_DAYS ago, with their answers."""
    cutoff = (db.utcnow().astimezone(LONDON).date() - timedelta(days=polls.RETENTION_DAYS)).isoformat()
    expired = db.polls.c.date_to < cutoff  # ISO dates compare correctly as strings
    with engine.begin() as conn:
        ids = db.polls.select().with_only_columns(db.polls.c.id).where(expired)
        answers = conn.execute(
            db.poll_responses.delete().where(db.poll_responses.c.poll_id.in_(ids))
        ).rowcount
        n = conn.execute(db.polls.delete().where(expired)).rowcount
    return n, answers


def refresh_backtest(engine: Engine) -> int | None:
    """Re-run the backtest if it hasn't run today (it replays the whole history)."""
    today = db.utcnow().astimezone(LONDON).date()
    with engine.connect() as conn:
        if forecast.load_backtest(conn).get("computed_on") == today.isoformat():
            return None
    return forecast.store_backtest(engine, today)["weeks"]


def run(engine: Engine) -> Pruned:
    out = Pruned()
    r = rollup.rollup(engine)
    out.rolled_up_slots, out.raw_slots_deleted = r.slots, r.pruned_slots
    out.backtest_weeks = refresh_backtest(engine)
    out.polls, out.answers = prune_polls(engine)
    out.rate_counters = ratelimit.prune(engine)
    return out
