"""Rate limits, so one person (or script) can't flood the site.

Two kinds:

* **Writes** (creating polls, answering, ...) are counted in the database, so
  the limit holds across every API instance a serverless host runs.
* **Reads** that can trigger a live fetch are limited per instance, in memory.
  UCL itself is protected separately by the shared cache in ``live``; this only
  stops one client hogging an instance.

Clients are identified by a salted hash of their IP address. Raw addresses are
never stored, and counters expire within a day.
"""

from __future__ import annotations

import hashlib
import os
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from datetime import timedelta

from fastapi import HTTPException, Request
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Engine

from . import db


@dataclass(frozen=True)
class Limit:
    count: int
    per: timedelta


# action -> limits, all of which must hold
WRITE_LIMITS: dict[str, tuple[Limit, ...]] = {
    "poll_create": (Limit(10, timedelta(hours=1)), Limit(30, timedelta(days=1))),
    "answer_add": (Limit(40, timedelta(hours=1)),),
    # Answers autosave as you paint, so edits are frequent but each is small.
    "answer_edit": (Limit(600, timedelta(hours=1)),),
    "answer_delete": (Limit(60, timedelta(hours=1)),),
    "booking": (Limit(60, timedelta(hours=1)),),
    "poll_edit": (Limit(60, timedelta(hours=1)),),
    "poll_delete": (Limit(20, timedelta(hours=1)),),
}

READ_LIMIT = Limit(90, timedelta(minutes=1))

MESSAGE = "Too many requests. Please wait a minute and try again."


def client_id(request: Request) -> str:
    """A stable, anonymous id for whoever sent the request."""
    ip = (
        request.headers.get("x-real-ip")
        or request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        or (request.client.host if request.client else "")
        or "unknown"
    )
    salt = os.environ.get("RATE_LIMIT_SALT", "findaroom")
    return hashlib.sha256(f"{salt}:{ip}".encode()).hexdigest()[:20]


def _upsert(engine: Engine):
    return pg_insert if engine.dialect.name == "postgresql" else sqlite_insert


def hit(engine: Engine, action: str, client: str) -> None:
    """Count one request; raise 429 if any of the action's limits is exceeded."""
    now = db.utcnow()
    epoch = int(now.timestamp())
    insert = _upsert(engine)
    with engine.begin() as conn:
        for limit in WRITE_LIMITS[action]:
            per = int(limit.per.total_seconds())
            window = epoch - epoch % per
            key = f"{action}:{client}:{per}:{window}"
            stmt = insert(db.rate_limits).values(
                key=key, count=1, expires_at=now + timedelta(seconds=window + per - epoch)
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["key"], set_={"count": db.rate_limits.c.count + 1}
            ).returning(db.rate_limits.c.count)
            count = conn.execute(stmt).scalar_one()
            if count > limit.count:
                retry = window + per - epoch
                raise HTTPException(429, MESSAGE, headers={"Retry-After": str(retry)})


def prune(engine: Engine) -> int:
    """Delete expired counters."""
    with engine.begin() as conn:
        return conn.execute(db.rate_limits.delete().where(db.rate_limits.c.expires_at < db.utcnow())).rowcount


class ReadLimiter:
    """Sliding-window limit per client, in this process's memory."""

    def __init__(self, limit: Limit = READ_LIMIT):
        self.limit = limit
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, client: str) -> None:
        now = time.monotonic()
        window = self.limit.per.total_seconds()
        q = self.hits[client]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= self.limit.count:
            raise HTTPException(429, MESSAGE, headers={"Retry-After": str(int(window - (now - q[0])) + 1)})
        q.append(now)
        if len(self.hits) > 10_000:  # forget idle clients so memory stays bounded
            for k in [k for k, v in self.hits.items() if not v or now - v[-1] > window]:
                del self.hits[k]
