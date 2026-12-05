"""API end to end: collector tables in a temp SQLite DB, LibCal replaced by a fake."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from findaroom import collect, db
from findaroom.libcal import Category, CategoryPage, Location, Slot, Space

LID, GID = 692, 5421
ROOMS = [
    Space("e1", 1, LID, GID, "Small Room", 4, "Group Study", "https://libcal/space/1"),
    Space("e2", 2, LID, GID, "Big Room", 8, "Group Study", "https://libcal/space/2", (302, 780)),
]
PAGE = CategoryPage(
    Category(GID, LID, "Group Study", False),
    ROOMS,
    [Location(LID, "Science Library")],
    [],
    {780: "Whiteboard", 302: "Laptop/Device Charging Available"},
)


class FakeAsyncClient:
    """Every room free all day tomorrow 09:00-17:00, except Big Room booked 12:00-14:00."""

    request_count = 0

    async def availability(self, page, start, end):
        day = start + timedelta(days=1)
        out = []
        for item in (1, 2):
            t = datetime(day.year, day.month, day.day, 9)
            while t.hour < 17:
                booked = item == 2 and 12 <= t.hour < 14
                e = t + timedelta(minutes=30)
                out.append(
                    Slot(
                        item,
                        f"{t:%Y-%m-%d %H:%M:%S}",
                        f"{e:%Y-%m-%d %H:%M:%S}",
                        "booked" if booked else "free",
                    )
                )
                t = e
        return out

    async def aclose(self):
        pass


@pytest.fixture
def client(db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    engine = db.get_engine()
    with engine.begin() as conn:
        collect.save_discovery(conn, [PAGE], db.utcnow())
    engine.dispose()
    from findaroom import api

    api._insight_cache.clear()  # module-level caches would leak between tests
    api._reads.hits.clear()
    with TestClient(api.app) as c:
        api.state["service"].client = FakeAsyncClient()
        yield c


def tomorrow():
    return (db.utcnow().astimezone(collect.LONDON) + timedelta(days=1)).date()


def test_locations(client):
    (loc,) = client.get("/api/locations").json()
    assert loc["name"] == "Science Library" and loc["rooms"] == 2 and loc["max_capacity"] == 8


def test_search_for_a_group(client):
    d = client.get("/api/search", params={"people": 6, "minutes": 120}).json()
    assert d["source"] == "live" and d["bookable_until"] == tomorrow().isoformat()
    # Only Big Room fits 6; its day splits around the 12:00-14:00 booking.
    spans = [(r["space"]["name"], r["start"][11:16], r["end"][11:16]) for r in d["results"]]
    assert spans == [("Big Room", "09:00", "12:00"), ("Big Room", "14:00", "17:00")]
    assert d["results"][0]["booking_url"] == f"https://libcal/space/2?date={tomorrow()}"


def test_search_time_window(client):
    d = client.get("/api/search", params={"people": 2, "minutes": 60, "earliest": "15:00"}).json()
    assert {(r["space"]["name"], r["start"][11:16], r["end"][11:16]) for r in d["results"]} == {
        ("Small Room", "15:00", "17:00"),
        ("Big Room", "15:00", "17:00"),
    }


def test_availability_day(client):
    d = client.get("/api/availability", params={"date": tomorrow().isoformat()}).json()
    by_name = {s["space"]["name"]: s for s in d["spaces"]}
    assert by_name["Small Room"]["free_minutes"] == 480
    assert by_name["Big Room"]["free_minutes"] == 360


def test_validation(client):
    assert client.get("/api/search", params={"minutes": 45}).status_code == 422
    assert client.get("/api/search", params={"earliest": "14:00", "latest": "13:00"}).status_code == 422


def test_insights_without_history(client):
    (i,) = client.get("/api/insights").json()
    assert i["advice"] == "Not enough data yet"


# --------------------------------------------------------------------------- group polls


def make_poll(client, **kw):
    t = tomorrow().isoformat()
    body = {
        "title": "Coursework",
        "people": 6,
        "minutes": 120,
        "date_from": t,
        "date_to": t,
        "earliest": "09:00",
        "latest": "17:00",
    } | kw
    r = client.post("/api/polls", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_poll_flow(client):
    created = make_poll(client)
    pid, admin = created["id"], created["admin_token"]
    t = tomorrow().isoformat()
    morning = [f"{t}T{h}" for h in ("09:00", "09:30", "10:00", "10:30", "11:00", "11:30")]

    a = client.post(
        f"/api/polls/{pid}/responses", json={"name": "Ana", "available": morning + ["1999-01-01T09:00"]}
    )
    assert a.status_code == 201
    ana = a.json()
    assert ana["edit_token"] and len(ana["available"]) == 6  # off-grid key dropped

    b = client.post(f"/api/polls/{pid}/responses", json={"name": "Ben", "available": morning[2:]})
    assert (
        client.post(f"/api/polls/{pid}/responses", json={"name": " ana ", "available": []}).status_code == 409
    )

    poll = client.get(f"/api/polls/{pid}").json()
    assert [x["name"] for x in poll["answers"]] == ["Ana", "Ben"]
    assert "edit_token" not in poll["answers"][0] or poll["answers"][0].get("edit_token") is None
    best = poll["options"][0]
    # Both free 10:00-12:00 and Big Room (the only one fitting 6) is free then.
    assert (best["start"][11:], best["end"][11:]) == ("10:00", "12:00")
    assert best["free"] == ["Ana", "Ben"] and best["room_count"] == 1
    assert best["rooms"][0]["space"]["name"] == "Big Room"
    assert poll["rooms_free"][f"{t}T12:00"] == 0 and poll["rooms_free"][f"{t}T09:00"] == 1

    # Editing needs your own token.
    rid = ana["id"]
    assert (
        client.put(f"/api/polls/{pid}/responses/{rid}", json={"name": "Ana", "available": []}).status_code
        == 403
    )
    r = client.put(
        f"/api/polls/{pid}/responses/{rid}",
        json={"name": "Ana K", "available": morning[:2]},
        headers={"X-Edit-Token": ana["edit_token"]},
    )
    assert r.status_code == 200 and r.json()["name"] == "Ana K"

    # Booking: creator only.
    space_id = best["rooms"][0]["space"]["id"]
    booking = {"space_id": space_id, "start": best["start"], "end": best["end"]}
    assert client.put(f"/api/polls/{pid}/booking", json=booking).status_code == 403
    assert (
        client.put(f"/api/polls/{pid}/booking", json=booking, headers={"X-Admin-Token": admin}).status_code
        == 204
    )
    assert client.get(f"/api/polls/{pid}").json()["booking"]["space"]["name"] == "Big Room"

    # Admin can remove someone's answer; strangers can't.
    bid = b.json()["id"]
    assert client.delete(f"/api/polls/{pid}/responses/{bid}").status_code == 403
    assert (
        client.delete(f"/api/polls/{pid}/responses/{bid}", headers={"X-Admin-Token": admin}).status_code
        == 204
    )


def test_poll_validation(client):
    t = tomorrow().isoformat()
    bad = {
        "title": "x",
        "people": 4,
        "minutes": 120,
        "date_from": t,
        "date_to": t,
        "earliest": "09:00",
        "latest": "10:00",
    }
    assert client.post("/api/polls", json=bad).status_code == 422
    assert client.get("/api/polls/doesnotexist").status_code == 404


def test_room_features(client):
    feats = {f["id"]: f for f in client.get("/api/features").json()}
    assert feats[780]["label"] == "Whiteboard" and feats[780]["rooms"] == 1
    assert feats[302]["label"] == "Charging"  # short label for LibCal's long name
    names = [s["name"] for s in client.get("/api/spaces", params={"feature": [780]}).json()]
    assert names == ["Big Room"]
    d = client.get("/api/search", params={"people": 2, "minutes": 60, "feature": [780, 302]}).json()
    assert {r["space"]["name"] for r in d["results"]} == {"Big Room"}
    assert client.get("/api/spaces", params={"feature": [999]}).json() == []


def test_poll_admin(client):
    created = make_poll(client)
    pid, admin = created["id"], created["admin_token"]
    t = tomorrow().isoformat()
    head = {"X-Admin-Token": admin}

    preview = client.get(f"/api/polls/{pid}/preview").json()
    assert preview["answers"] == 0 and preview["closed"] is False and preview["title"]

    # Only the creator can edit; settings are validated together.
    assert client.patch(f"/api/polls/{pid}", json={"title": "New"}).status_code == 403
    assert client.patch(f"/api/polls/{pid}", json={"latest": "09:30"}, headers=head).status_code == 422
    r = client.patch(
        f"/api/polls/{pid}", json={"title": "  Revision   session ", "latest": "18:00"}, headers=head
    )
    assert r.status_code == 204
    poll = client.get(f"/api/polls/{pid}").json()
    assert poll["title"] == "Revision session" and poll["latest"] == "18:00"

    # Closing stops new answers and edits; reopening allows them again.
    a = client.post(f"/api/polls/{pid}/responses", json={"name": "Ana", "available": [f"{t}T09:00"]}).json()
    assert client.patch(f"/api/polls/{pid}", json={"closed": True}, headers=head).status_code == 204
    assert client.get(f"/api/polls/{pid}").json()["closed"] is True
    assert (
        client.post(f"/api/polls/{pid}/responses", json={"name": "Ben", "available": []}).status_code == 409
    )
    edit = client.put(
        f"/api/polls/{pid}/responses/{a['id']}",
        json={"name": "Ana", "available": []},
        headers={"X-Edit-Token": a["edit_token"]},
    )
    assert edit.status_code == 409
    client.patch(f"/api/polls/{pid}", json={"closed": False}, headers=head)
    assert (
        client.post(f"/api/polls/{pid}/responses", json={"name": "Ben", "available": []}).status_code == 201
    )

    # Deleting: creator only, and it takes the answers with it.
    assert client.delete(f"/api/polls/{pid}").status_code == 403
    assert client.delete(f"/api/polls/{pid}", headers=head).status_code == 204
    assert client.get(f"/api/polls/{pid}").status_code == 404
