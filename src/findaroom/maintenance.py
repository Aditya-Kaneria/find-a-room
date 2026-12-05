"""Housekeeping, run after each collector run: delete expired polls and old counters."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.engine import Engine

from . import db, polls, ratelimit
from .collect import LONDON

log = logging.getLogger(__name__)


@dataclass
class Pruned:
    polls: int = 0
    answers: int = 0
    rate_counters: int = 0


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


def run(engine: Engine) -> Pruned:
    out = Pruned()
    out.polls, out.answers = prune_polls(engine)
    out.rate_counters = ratelimit.prune(engine)
    return out
