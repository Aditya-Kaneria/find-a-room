"""Protections for a public deployment: shared LibCal cache, rate limits, poll expiry."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select
from test_api import GID, PAGE, FakeAsyncClient, client  # noqa: F401 - client is a fixture

from findaroom import collect, db, live, maintenance, polls, ratelimit


class CountingClient(FakeAsyncClient):
    def __init__(self, fail=False):
        self.calls = 0
        self.fail = fail

    async def availability(self, page, start, end):
        self.calls += 1
        if self.fail:
            raise RuntimeError("LibCal is down")
        return await super().availability(page, start, end)


@pytest.fixture
def engine(engine):  # the conftest database, plus one library's rooms
    with engine.begin() as conn:
        collect.save_discovery(conn, [PAGE], db.utcnow())
    return engine


def fetch(service):
    return asyncio.run(service.categories([GID]))[0]


# --------------------------------------------------------------------------- shared cache


def test_instances_share_one_fetch(engine):
    a, b = CountingClient(), CountingClient()
    first = fetch(live.AvailabilityService(engine, a))
    second = fetch(live.AvailabilityService(engine, b))  # a separate instance, same database
    assert first.source == second.source == "live"
    assert (a.calls, b.calls) == (1, 0)
    assert sum(len(v) for v in second.slots.values()) == sum(len(v) for v in first.slots.values())


def test_stale_shared_cache_is_refetched(engine):
    a, b = CountingClient(), CountingClient()
    fetch(live.AvailabilityService(engine, a))
    with engine.begin() as conn:
        conn.execute(db.live_cache.update().values(fetched_at=db.utcnow() - live.CACHE_TTL * 2))
    fetch(live.AvailabilityService(engine, b))
    assert b.calls == 1


def test_failure_backs_off_without_waiting(engine, monkeypatch):
    monkeypatch.setattr(live, "PEER_WAIT_S", 30)  # would hang the test if we waited
    down = CountingClient(fail=True)
    assert fetch(live.AvailabilityService(engine, down)).source == "stored"
    retry = CountingClient()
    assert fetch(live.AvailabilityService(engine, retry)).source == "stored"
    assert (down.calls, retry.calls) == (1, 0)  # nobody asks UCL again during the back-off


def test_waits_for_another_instance_then_falls_back(engine, monkeypatch):
    monkeypatch.setattr(live, "PEER_WAIT_S", 0.5)
    with engine.begin() as conn:  # another instance holds the lease and never finishes
        conn.execute(db.live_cache.insert().values(category_id=GID, lease_until=db.utcnow() + live.LEASE))
    c = CountingClient()
    assert fetch(live.AvailabilityService(engine, c)).source == "stored"
    assert c.calls == 0


# --------------------------------------------------------------------------- rate limits

POLL = {
    "title": "Limits",
    "people": 2,
    "minutes": 60,
    "date_from": "2030-01-07",
    "date_to": "2030-01-08",
    "earliest": "10:00",
    "latest": "12:00",
}


def test_poll_creation_is_rate_limited(client):  # noqa: F811
    for _ in range(10):
        assert client.post("/api/polls", json=POLL).status_code == 201
    r = client.post("/api/polls", json=POLL)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert "wait" in r.json()["detail"]
    # Someone else is unaffected.
    assert client.post("/api/polls", json=POLL, headers={"x-real-ip": "203.0.113.9"}).status_code == 201


def test_counters_store_no_raw_ip(client):  # noqa: F811
    client.post("/api/polls", json=POLL, headers={"x-real-ip": "203.0.113.9"})
    from findaroom import api

    with api.state["engine"].connect() as conn:
        keys = conn.execute(select(db.rate_limits.c.key)).scalars().all()
    assert keys and not any("203.0.113.9" in k for k in keys)


def test_read_limiter():
    limiter = ratelimit.ReadLimiter(ratelimit.Limit(3, timedelta(minutes=1)))
    for _ in range(3):
        limiter.check("a")
    with pytest.raises(Exception) as e:
        limiter.check("a")
    assert e.value.status_code == 429
    limiter.check("b")


def test_expired_counters_are_pruned(engine):
    with engine.begin() as conn:
        conn.execute(db.rate_limits.insert().values(key="x", count=1, expires_at=db.utcnow() - timedelta(1)))
        conn.execute(db.rate_limits.insert().values(key="y", count=1, expires_at=db.utcnow() + timedelta(1)))
    assert ratelimit.prune(engine) == 1


# --------------------------------------------------------------------------- poll expiry


def test_old_polls_are_deleted_with_their_answers(engine):
    today = db.utcnow().astimezone(collect.LONDON).date()
    old = (today - timedelta(days=polls.RETENTION_DAYS + 1)).isoformat()
    recent = (today - timedelta(days=polls.RETENTION_DAYS - 1)).isoformat()
    with engine.begin() as conn:
        for pid, last_day in (("old", old), ("recent", recent)):
            conn.execute(
                db.polls.insert().values(
                    id=pid,
                    title="t",
                    people=2,
                    minutes=60,
                    date_from=last_day,
                    date_to=last_day,
                    earliest="10:00",
                    latest="12:00",
                    admin_token_hash="h",
                    created_at=db.utcnow(),
                )
            )
            conn.execute(
                db.poll_responses.insert().values(
                    poll_id=pid,
                    name="Ana",
                    available="",
                    edit_token_hash="h",
                    created_at=db.utcnow(),
                    updated_at=db.utcnow(),
                )
            )
    pruned = maintenance.run(engine)
    assert (pruned.polls, pruned.answers) == (1, 1)
    with engine.connect() as conn:
        assert conn.execute(select(db.polls.c.id)).scalars().all() == ["recent"]
        assert conn.execute(select(db.poll_responses.c.poll_id)).scalars().all() == ["recent"]


def test_poll_says_when_it_expires(client):  # noqa: F811
    pid = client.post("/api/polls", json=POLL).json()["id"]
    assert client.get(f"/api/polls/{pid}").json()["expires_on"] == polls.expires_on(POLL["date_to"])
    missing = client.get("/api/polls/nope")
    assert missing.status_code == 404 and "expired" in missing.json()["detail"]
