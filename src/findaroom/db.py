"""Database schema.

Designed to stay small enough for a free hosted Postgres tier. We never store
full snapshots. Instead:

* ``slots`` holds one row per (space, 30-minute slot): when we first saw it,
  its current status and when it was first booked. That's enough to answer
  "how far ahead does this room get booked?".
* ``slot_changes`` holds only transitions (free -> booked, booked -> free, ...),
  each with the window in which it happened: between ``prev_observed_at`` (last
  run that saw the old status) and ``observed_at`` (first run that saw the new
  one).
* ``runs`` records every collector run, so gaps in the data are visible.

All timestamps are stored in UTC. LibCal reports slot times in Europe/London
local time; the collector converts them.

Works on SQLite (local development) and Postgres (production) unchanged.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    SmallInteger,
    String,
    Table,
    Text,
    TypeDecorator,
    create_engine,
)
from sqlalchemy.engine import Engine

DEFAULT_DATABASE_URL = "sqlite:///data/findaroom.db"


class UTCDateTime(TypeDecorator):
    """Timezone-aware datetimes stored as UTC, on any backend.

    SQLite has no timezone type, so values go in as naive UTC and come back
    with ``tzinfo=UTC`` attached.
    """

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(DateTime(timezone=dialect.name == "postgresql"))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware values")
        value = value.astimezone(UTC)
        return value if dialect.name == "postgresql" else value.replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


metadata = MetaData()

locations = Table(
    "locations",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),  # LibCal lid
    Column("name", Text, nullable=False),
)

categories = Table(
    "categories",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),  # LibCal gid
    Column("location_id", Integer, ForeignKey("locations.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("is_seat_booking", Boolean, nullable=False),
    Column("active", Boolean, nullable=False, default=True),
)

spaces = Table(
    "spaces",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("key", String(32), nullable=False, unique=True),  # "e<eid>" or "s<seatId>"
    Column("item_id", Integer, nullable=False),
    Column("location_id", Integer, ForeignKey("locations.id"), nullable=False),
    Column("category_id", Integer, ForeignKey("categories.id"), nullable=False),
    Column("name", Text, nullable=False),
    Column("capacity", SmallInteger, nullable=False),  # 0 for single seats
    Column("grouping", Text, nullable=False),
    Column("url", Text, nullable=False),
    Column("filter_ids", Text, nullable=False, default=""),  # comma-separated
    Column("active", Boolean, nullable=False, default=True),
    Column("first_seen_at", UTCDateTime, nullable=False),
    Column("last_seen_at", UTCDateTime, nullable=False),  # last discovery that listed it
)

# Room features LibCal lets you filter by; spaces.filter_ids refers to these.
features = Table(
    "features",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("name", Text, nullable=False),
)

slots = Table(
    "slots",
    metadata,
    Column("space_id", Integer, ForeignKey("spaces.id"), primary_key=True),
    Column("start", UTCDateTime, primary_key=True),
    Column("minutes", SmallInteger, nullable=False),
    Column("status", String(32), nullable=False),  # free | booked | gone | other
    Column("first_seen_at", UTCDateTime, nullable=False),
    Column("first_status", String(32), nullable=False),
    # First time the slot was observed booked (None if never). When the slot was
    # booked already at first sight, this equals first_seen_at.
    Column("booked_at", UTCDateTime),
    # Last run that saw it free before it was first booked: the booking happened
    # in (free_until, booked_at]. None if it was never seen free first.
    Column("free_until", UTCDateTime),
    Column("last_changed_at", UTCDateTime, nullable=False),
    Column("n_changes", SmallInteger, nullable=False, default=0),
)
Index("ix_slots_start", slots.c.start)

slot_changes = Table(
    "slot_changes",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("space_id", Integer, ForeignKey("spaces.id"), nullable=False),
    Column("start", UTCDateTime, nullable=False),
    Column("old_status", String(32), nullable=False),
    Column("new_status", String(32), nullable=False),
    Column("prev_observed_at", UTCDateTime, nullable=False),
    Column("observed_at", UTCDateTime, nullable=False),
)
Index("ix_slot_changes_slot", slot_changes.c.space_id, slot_changes.c.start)

runs = Table(
    "runs",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("started_at", UTCDateTime, nullable=False),
    Column("finished_at", UTCDateTime),
    Column("ok", Boolean, nullable=False, default=False),
    Column("discovered", Boolean, nullable=False, default=False),
    Column("requests", Integer, nullable=False, default=0),
    Column("slots_seen", Integer, nullable=False, default=0),
    Column("new_slots", Integer, nullable=False, default=0),
    Column("changes", Integer, nullable=False, default=0),
    Column("failed_categories", Text, nullable=False, default=""),
    Column("error", Text),
)

# --------------------------------------------------------------------------- forecast statistics
#
# Finished slots are rolled up into ``slot_stats``, one row per (local day, local
# hour, category, capacity). For each lead time in STAT_LEADS it records how
# many slots we were watching that far ahead (``w_<h>``) and how many of those
# were still free then (``f_<h>``). That's everything the forecasts need, at a
# fraction of the size of the raw slots, which are then deleted.

STAT_LEADS = (0, 1, 2, 3, 4, 6, 8, 12, 18, 24, 30, 36, 48, 60, 72, 84, 96, 120, 144, 168, 240, 336)

slot_stats = Table(
    "slot_stats",
    metadata,
    Column("day", String(10), primary_key=True),  # local date, YYYY-MM-DD
    Column("hour", SmallInteger, primary_key=True),  # local hour of the slot's start
    Column("category_id", Integer, primary_key=True),
    Column("capacity", SmallInteger, primary_key=True),
    Column("location_id", Integer, nullable=False),
    Column("is_seat", Boolean, nullable=False),
    Column("slots", Integer, nullable=False),  # finished slots in this bucket
    Column("booked", Integer, nullable=False),  # booked at some point before starting
    Column("cancelled", Integer, nullable=False),  # booked, then free again at the start
    *[Column(f"w_{h}", Integer, nullable=False, default=0) for h in STAT_LEADS],
    *[Column(f"f_{h}", Integer, nullable=False, default=0) for h in STAT_LEADS],
)
Index("ix_slot_stats_location", slot_stats.c.location_id, slot_stats.c.day)

# When new days open for booking: slots first seen (after collection began),
# counted by how many days ahead and at what local hour they appeared.
release_stats = Table(
    "release_stats",
    metadata,
    Column("location_id", Integer, primary_key=True),
    Column("is_seat", Boolean, primary_key=True),
    Column("days_ahead", SmallInteger, primary_key=True),
    Column("hour", SmallInteger, primary_key=True),
    Column("slots", Integer, nullable=False),
)

# Small key-value store: the rollup watermark, the latest backtest results.
meta = Table(
    "meta",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", Text, nullable=False),
    Column("updated_at", UTCDateTime, nullable=False),
)


# --------------------------------------------------------------------------- group polls
#
# When2Meet-style: no accounts. A poll is reached by its random id (the share
# link). Whoever creates it gets an admin token; each respondent gets an edit
# token for their own answer. Only hashes of the tokens are stored.
#
# Times in polls are London wall-clock slot keys, "YYYY-MM-DDTHH:MM" (the start
# of a 30-minute slot), because that's what people pick on a calendar grid.

polls = Table(
    "polls",
    metadata,
    Column("id", String(16), primary_key=True),
    Column("title", String(80), nullable=False),
    Column("people", SmallInteger, nullable=False),
    Column("minutes", SmallInteger, nullable=False),
    Column("date_from", String(10), nullable=False),  # YYYY-MM-DD, London
    Column("date_to", String(10), nullable=False),
    Column("earliest", String(5), nullable=False),  # HH:MM
    Column("latest", String(5), nullable=False),
    Column("location_ids", Text, nullable=False, default=""),  # comma-separated; empty = all
    Column("admin_token_hash", String(64), nullable=False),
    Column("created_at", UTCDateTime, nullable=False),
    # Set by the creator once a room is booked.
    Column("booked_space_id", Integer, ForeignKey("spaces.id")),
    Column("booked_start", String(16)),
    Column("booked_end", String(16)),
    Column("closed_at", UTCDateTime),  # the creator stopped new answers
)

poll_responses = Table(
    "poll_responses",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("poll_id", String(16), ForeignKey("polls.id", ondelete="CASCADE"), nullable=False),
    Column("name", String(40), nullable=False),
    Column("available", Text, nullable=False, default=""),  # comma-separated slot keys
    Column("edit_token_hash", String(64), nullable=False),
    Column("created_at", UTCDateTime, nullable=False),
    Column("updated_at", UTCDateTime, nullable=False),
)
Index("ix_poll_responses_poll", poll_responses.c.poll_id)

# Shared cache of live LibCal fetches, so every API instance (serverless hosts
# run several) reuses one fetch per category instead of each asking UCL.
live_cache = Table(
    "live_cache",
    metadata,
    Column("category_id", Integer, primary_key=True),
    Column("fetched_at", UTCDateTime),
    Column("payload", Text),  # JSON: [[space_id, start_epoch, end_epoch, status], ...]
    Column("lease_until", UTCDateTime),  # an instance is fetching until then
    Column("backoff_until", UTCDateTime),  # UCL failed; nobody retries until then
)

# Fixed-window request counters for rate limiting. ``key`` is
# "<action>:<hashed client>:<window start>", so no raw IP addresses are stored.
rate_limits = Table(
    "rate_limits",
    metadata,
    Column("key", String(120), primary_key=True),
    Column("count", Integer, nullable=False),
    Column("expires_at", UTCDateTime, nullable=False),
)
Index("ix_rate_limits_expires", rate_limits.c.expires_at)


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
    # Hosted providers hand out postgres:// or postgresql:// URLs; use psycopg 3.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    return url


def get_engine(url: str | None = None) -> Engine:
    url = url or database_url()
    if url.startswith("sqlite:///"):
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    engine = create_engine(url, pool_pre_ping=True)
    metadata.create_all(engine)
    _add_missing_columns(engine)
    return engine


# Columns added after a table first shipped. create_all() makes new tables but
# never alters existing ones, so add these by hand (both dialects accept this).
_ADDED_COLUMNS = [("polls", "closed_at", "TIMESTAMP WITH TIME ZONE")]


def _add_missing_columns(engine: Engine) -> None:
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    for table, column, sql_type in _ADDED_COLUMNS:
        if column not in {c["name"] for c in insp.get_columns(table)}:
            with engine.begin() as conn:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}"))


def utcnow() -> datetime:
    return datetime.now(UTC)
