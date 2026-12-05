"""Client for UCL's public LibCal (Springshare) room-booking site.

Everything here uses the same unauthenticated endpoints the public booking
pages use. Nothing logs in, and the responses contain no information about
who made a booking.

Two kinds of request:

* Discovery: GET ``/spaces?lid=<location>&gid=<category>`` HTML pages. Each
  embeds the location list, the category list and a ``resources.push({...})``
  call per bookable room or seat.
* Availability: POST ``/spaces/availability/grid``, which returns JSON with
  one entry per 30-minute slot. A slot carrying ``className`` is unavailable
  (``s-lc-eq-checkout`` means booked); a slot without it is free.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Self

import httpx

BASE_URL = "https://library-calendars.ucl.ac.uk"
USER_AGENT = "FindARoom/0.1 (unofficial study-space availability tracker)"

# Be polite: pause between consecutive requests to UCL's server.
REQUEST_DELAY_S = 0.5


@dataclass(frozen=True)
class Location:
    id: int
    name: str


@dataclass(frozen=True)
class Category:
    id: int
    location_id: int
    name: str
    is_seat_booking: bool


@dataclass(frozen=True)
class Space:
    """A bookable room or seat."""

    key: str  # "e<eid>" for spaces, "s<seatId>" for seats: the two id ranges differ
    item_id: int  # the id availability slots refer to
    location_id: int
    category_id: int
    name: str
    capacity: int
    grouping: str
    url: str
    filter_ids: tuple[int, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Slot:
    item_id: int
    start: str  # local Europe/London wall time, "YYYY-MM-DD HH:MM:SS"
    end: str
    status: str  # "free" | "booked" | raw className for anything unexpected


@dataclass
class CategoryPage:
    category: Category
    spaces: list[Space]
    location_options: list[Location]
    category_options: list[tuple[int, str]]
    features: dict[int, str] = field(default_factory=dict)  # LibCal filter id -> name


# --------------------------------------------------------------------------- parsing

_SELECT_RE = r'<select[^>]*\bid="{id}"[^>]*>(.*?)</select>'
_OPTION_RE = re.compile(r'<option[^>]*value="(\d+)"[^>]*>([^<]*)')
_RESOURCE_RE = re.compile(r"resources\.push\(\{(.*?)\}\);", re.DOTALL)
_FIELD_RE = re.compile(r"""(\w+):\s*('(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*"|\[[^\]]*\]|-?\d+)""")


def _js_string(literal: str) -> str:
    """Decode a single- or double-quoted JS string literal (with \\uXXXX escapes)."""
    body = literal[1:-1]
    if literal[0] == "'":
        body = body.replace("\\'", "'").replace('"', '\\"')
    return json.loads(f'"{body}"')


def _js_value(literal: str):
    if literal[0] in "'\"":
        return _js_string(literal)
    if literal[0] == "[":
        return [int(x) for x in re.findall(r"-?\d+", literal)]
    return int(literal)


def _select_options(html: str, select_id: str) -> list[tuple[int, str]]:
    m = re.search(_SELECT_RE.format(id=select_id), html, re.DOTALL)
    if not m:
        return []
    return [
        (int(v), _clean(label))
        for v, label in _OPTION_RE.findall(m.group(1))
        if int(v) != 0  # "Show All" / placeholder
    ]


def _clean(text: str) -> str:
    import html as _html

    return " ".join(_html.unescape(text).split())


_FILTERS_RE = re.compile(r"searchFilters:\s*(\{.*?\}),\s*$", re.MULTILINE)


def _features(html: str) -> dict[int, str]:
    """Room features ("Whiteboard", "Wheelchair Accessible", ...) named on the page."""
    m = _FILTERS_RE.search(html)
    if not m:
        return {}
    try:
        raw = json.loads(m.group(1))
    except ValueError:
        return {}
    return {
        int(k): _clean(v.get("name", "")) for k, v in raw.items() if isinstance(v, dict) and v.get("name")
    }


def _page_var(html: str, name: str) -> int | None:
    m = re.search(rf"\b{name}:\s*(-?\d+)", html)
    return int(m.group(1)) if m else None


def parse_category_page(html: str) -> CategoryPage:
    location_id = _page_var(html, "locationId")
    category_id = _page_var(html, "groupId")
    if location_id is None or category_id is None:
        raise ValueError("page has no springyPage locationId/groupId")
    is_seat = bool(_page_var(html, "isSeatBooking"))

    locations = [Location(i, n) for i, n in _select_options(html, "lid")]
    categories = _select_options(html, "gid")
    cat_name = dict(categories).get(category_id, "")

    spaces: list[Space] = []
    for block in _RESOURCE_RE.findall(html):
        f = {k: _js_value(v) for k, v in _FIELD_RE.findall(block)}
        item_id = f["seatId"] if is_seat else f["eid"]
        spaces.append(
            Space(
                key=f"{'s' if is_seat else 'e'}{item_id}",
                item_id=item_id,
                location_id=f.get("lid", location_id),
                category_id=f.get("gid", category_id),
                name=_clean(f.get("title", "")),
                capacity=int(f.get("capacity") or 0),
                grouping=_clean(f.get("grouping", "")),
                url=BASE_URL + f.get("url", ""),
                filter_ids=tuple(f.get("filterIds", [])),
            )
        )

    return CategoryPage(
        category=Category(category_id, location_id, cat_name, is_seat),
        spaces=spaces,
        location_options=locations,
        category_options=categories,
        features=_features(html),
    )


def parse_grid(payload: dict) -> list[Slot]:
    slots = []
    for s in payload.get("slots", []):
        cls = s.get("className")
        status = "free" if not cls else ("booked" if cls == "s-lc-eq-checkout" else cls)
        slots.append(Slot(int(s["itemId"]), s["start"], s["end"], status))
    return slots


# --------------------------------------------------------------------------- client


class LibCalClient:
    def __init__(self, delay_s: float = REQUEST_DELAY_S, timeout_s: float = 30.0):
        self._http = httpx.Client(
            base_url=BASE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout_s,
            follow_redirects=True,
        )
        self._delay = delay_s
        self._last = 0.0
        self.request_count = 0

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def _throttle(self) -> None:
        wait = self._last + self._delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self._last = time.monotonic()
        self.request_count += 1

    def _request(self, method: str, url: str, **kw) -> httpx.Response:
        for attempt in range(3):
            self._throttle()
            try:
                r = self._http.request(method, url, **kw)
                if r.status_code < 500:
                    r.raise_for_status()
                    return r
            except httpx.TransportError:
                if attempt == 2:
                    raise
            time.sleep(2**attempt)
        r.raise_for_status()
        return r

    # -- discovery

    def category_page(self, location_id: int, category_id: int | None = None) -> CategoryPage:
        params = {"lid": location_id}
        if category_id:
            params["gid"] = category_id
        return parse_category_page(self._request("GET", "/spaces", params=params).text)

    def discover(self) -> list[CategoryPage]:
        """Walk every location and category reachable from the public pages."""
        first = self.category_page(692)  # any valid location; it lists the others
        location_ids = [loc.id for loc in first.location_options] or [692]

        pages: dict[tuple[int, int], CategoryPage] = {}
        for lid in location_ids:
            default = first if lid == first.category.location_id else self.category_page(lid)
            pages[(lid, default.category.id)] = default
            for gid, _ in default.category_options:
                if (lid, gid) not in pages:
                    pages[(lid, gid)] = self.category_page(lid, gid)

        # Location names come from the dropdown, which every page carries.
        return list(pages.values())

    # -- availability

    def availability(self, page: CategoryPage, start: date, end: date) -> list[Slot]:
        """All slots for one category from ``start`` (inclusive) to ``end`` (exclusive)."""
        out: list[Slot] = []
        for page_index in range(MAX_GRID_PAGES):
            r = self._request("POST", GRID_PATH, **grid_request(page, start, end, page_index))
            if _merge_grid_page(out, parse_grid(r.json()), len(page.spaces)):
                break
        return out


class AsyncLibCalClient:
    """Async availability fetching, for the API (many categories at once)."""

    def __init__(self, max_concurrency: int = 4, timeout_s: float = 20.0):
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"User-Agent": USER_AGENT},
            timeout=timeout_s,
            follow_redirects=True,
        )
        self._sem = asyncio.Semaphore(max_concurrency)
        self.request_count = 0

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _post_grid(self, page: CategoryPage, start: date, end: date, page_index: int) -> dict:
        async with self._sem:
            for attempt in range(3):
                self.request_count += 1
                try:
                    r = await self._http.post(GRID_PATH, **grid_request(page, start, end, page_index))
                    if r.status_code < 500:
                        r.raise_for_status()
                        return r.json()
                except httpx.TransportError:
                    if attempt == 2:
                        raise
                await asyncio.sleep(2**attempt)
            r.raise_for_status()
            return r.json()

    async def availability(self, page: CategoryPage, start: date, end: date) -> list[Slot]:
        out: list[Slot] = []
        for page_index in range(MAX_GRID_PAGES):
            payload = await self._post_grid(page, start, end, page_index)
            if _merge_grid_page(out, parse_grid(payload), len(page.spaces)):
                break
        return out


GRID_PATH = "/spaces/availability/grid"
MAX_GRID_PAGES = 20


def grid_request(page: CategoryPage, start: date, end: date, page_index: int = 0) -> dict:
    """httpx keyword arguments for one availability-grid POST."""
    cat = page.category
    return {
        "data": {
            "lid": cat.location_id,
            "gid": cat.id,
            "eid": -1,
            "seat": int(cat.is_seat_booking),
            "seatId": 0,
            "zone": 0,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "pageIndex": page_index,
            "pageSize": max(18, len(page.spaces)),
        },
        "headers": {
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{BASE_URL}/spaces?lid={cat.location_id}&gid={cat.id}",
        },
    }


def _merge_grid_page(out: list[Slot], slots: list[Slot], n_spaces: int) -> bool:
    """Add one grid page's slots to ``out``; return True when there is nothing more to fetch.

    The grid is paginated by resource: stop once every room is covered, or when
    a page brings nothing new (end of the list, or pageIndex being ignored).
    """
    before = {s.item_id for s in out}
    new = [s for s in slots if s.item_id not in before]
    out.extend(new)
    return not new or len(before | {s.item_id for s in new}) >= n_spaces


def booking_url(space_url: str, day: date | None = None) -> str:
    """Deep link to a space's LibCal page, opened on ``day``."""
    return f"{space_url}?date={day.isoformat()}" if day else space_url
