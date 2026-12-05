# Find A Room

**Find a free UCL study room for your group, know how far ahead to book it, and agree on a time
with everyone, in one place.**

[**Live site →**](https://find-a-room-api.vercel.app) · [How it works](https://find-a-room-api.vercel.app/about) · [Deploy your own](docs/DEPLOY.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/find-dark.png">
  <img alt="Find: every free room that fits a group of five for two hours, grouped by day, each with a Book link" src="docs/screenshots/find.png">
</picture>

*Unofficial, not affiliated with UCL. It reads the same public availability data UCL's booking
pages use, never logs in, and never books anything: booking happens on UCL's own site.*

## The problem

UCL's study rooms are booked through [LibCal](https://library-calendars.ucl.ac.uk/r). It answers
one question well: *is this room free at this time?* Students usually have different questions:

- **"Where can five of us sit for two hours tomorrow afternoon?"** LibCal makes you open each
  library and room category one by one, and scan a grid per day.
- **"How early do I need to book?"** Some rooms go days ahead, some are free an hour before.
  Nobody knows which, so people either book far too early or miss out.
- **"When are we all free?"** Group projects pick a time in a group chat, then someone discovers
  there's no room then.

## What it does

| | |
|---|---|
| **Find.** Group size, length, day, time of day, library and must-have features (whiteboard, accessible, …) → every free block that fits, across all 11 libraries and every bookable day, each with a deep link that opens the room's booking page on the right day. Searches live in the URL and are remembered. | ![Browse: one day's timeline for every room in a library](docs/screenshots/browse.png) |
| **Plan.** A [When2Meet](https://www.when2meet.com)-style poll with no accounts: share a link, everyone paints their free times, and the best times are ranked by who's free *and* list the rooms free then. Link previews show the poll's own title and dates; the creator can edit, close or delete it. | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/poll-dark.png"><img alt="A group poll: five people's availability painted on a grid, with the best times listed alongside free rooms" src="docs/screenshots/poll.png"></picture> |
| **Insights.** "Book at least 2 days ahead" per library, for the current part of UCL's year, with a chart of how availability drains as the day approaches (and a bad-day band), cancellation rates, when new days open, and an honest accuracy check. | <picture><source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/insights-dark.png"><img alt="Insights: per-library booking advice and an availability-versus-lead-time curve with a confidence band" src="docs/screenshots/insights.png"></picture> |

It also works as an installable app on phones, follows the system's light or dark mode, and is
keyboard accessible (including the poll grids).

<p align="center"><img alt="The poll page on a phone" src="docs/screenshots/poll-mobile.png" width="300"></p>

## How it's built

```mermaid
flowchart LR
    L[("UCL LibCal<br/>public availability pages")]

    subgraph GA["GitHub Actions · every 30 min"]
        C["Collector<br/>discover → fetch → diff"]
        M["Housekeeping<br/>rollup · backtest · expiry"]
    end

    DB[("Neon Postgres<br/>slots · changes · slot_stats<br/>polls · live cache · rate limits")]

    subgraph V["Vercel · London"]
        A["FastAPI<br/>/api/*"]
        W["Next.js<br/>site"]
    end

    U(["Students"])

    L -- "23 requests a run" --> C
    C --> DB
    M --> DB
    A <--> DB
    A -. "live fetch, shared 3-min cache<br/>one instance at a time" .-> L
    W -- "/api" --> A
    U --> W
```

- **Collector** (Python, scheduled on GitHub Actions). About once a day it walks every location
  and category page to discover the 400-odd rooms and seats. Every 30 minutes it fetches each
  category's whole booking window (one request each), diffs it against the stored state, and
  writes only the changes, in one transaction. Every 30-minute slot of every space has a
  history: when it was first seen and the window in which it was booked or cancelled.
- **API** (FastAPI on Vercel). Search and availability are live; forecasts and polls come
  from the database.
- **Site** (Next.js 16 on Vercel, same origin as the API).

## Engineering highlights

### Forecasting how far ahead to book

For every finished slot, the collector knows whether it was still free 1 hour, 1 day, 3 days…
before it started. Two hours after an hour ends, its slots are rolled up into `slot_stats` (one
row per day × hour × category × room size, with counts at 22 lead times), exactly once: the
watermark moves in the same transaction as the counts. Raw slots are then kept for 14 days only,
so storage grows by about 90 MB a year.

From those counts, for a given library, part of the year (term, reading week, exams,
holidays), time of day, day type and group size:

- **Shrinkage.** Small groups of data are noisy, so each estimate is pulled towards its parent
  (all libraries → library → period → …), more strongly the less data it has (Beta-binomial,
  `K = 20`). Recent weeks count more (28-day half-life).
- **Advice for a bad day, not an average one.** "Book at least *h* ahead" is the longest lead at
  which a slot is still free more than half the time *at the lower end of a confidence
  interval*. Nothing is shown from fewer than 30 slots; until then it says "Not enough data yet".
- **Measured, not assumed.** Once a day, each past week is predicted using only the weeks before
  it and scored against what happened (Brier score, skill against always guessing the average,
  and a calibration table). The Insights page shows the result.

![Accuracy: skill score and a calibration chart comparing predicted with observed availability](docs/screenshots/accuracy.png)

### Live, but polite to UCL

Search hits LibCal directly so results are current, but the site must never become a load
problem for UCL. Serverless hosts run many API instances, so an in-memory cache isn't enough:
each category's fetch is cached for 3 minutes **in Postgres**, shared by every instance, with
a short lease so only one instance asks UCL at a time. However busy the site gets, UCL sees
about one request per category every 3 minutes. If LibCal is down, responses fall back to the
collector's data, and every response says which source it used and how old it is.

### Public, without accounts

- **Poll links are the only key.** Ids are random; admin and edit tokens stay in the browser
  that made them, and only their hashes are stored.
- **Rate limits that hold across instances.** Counted in the database per client, where a
  client is a salted hash of its IP address. Raw addresses are never stored, and counters
  expire within a day. Over the limit, `429` with `Retry-After`.
- **Data expires.** Polls and their answers are deleted 30 days after their last day, and the
  poll page says so.

### Testing and CI

65 tests (pytest) cover parsing LibCal's pages, the collector's diffing, rollups, forecasts,
search, polls, rate limits and the shared cache. They run on SQLite locally and **against a real
Postgres** in CI, which then lints, type-checks and builds the web app.

## Tech stack

**Python 3.12** · uv · FastAPI · SQLAlchemy Core · psycopg 3 · pytest · ruff<br/>
**TypeScript** · Next.js 16 (App Router, Cache Components) · React · Tailwind CSS 4 · SWR<br/>
**Infrastructure** · Neon Postgres · Vercel (Services) · GitHub Actions

## Running it locally

```bash
uv sync
uv run findaroom collect      # one collector run into data/findaroom.db (SQLite)
uv run findaroom serve        # API on :8000, docs at /docs
```

```bash
cd web && npm install && npm run dev   # site on http://localhost:3000
```

```bash
uv run pytest
```

[docs/DEPLOY.md](docs/DEPLOY.md) covers deploying the collector, database and site, and
[web/README.md](web/README.md) the frontend's pages.

<details>
<summary><b>API reference</b></summary>

| Endpoint | What it answers |
|---|---|
| `GET /api/search?people=5&minutes=120&earliest=09:00&latest=19:00` | Every free block that fits the group, across all libraries and every bookable day, each with a booking deep link |
| `GET /api/availability?date=2026-12-07&location_id=692` | One day's slot grid per space |
| `GET /api/locations`, `GET /api/spaces` | What exists (filter by `location_id`, `kind=room\|seat\|any`, `min_capacity`, `feature`) |
| `GET /api/features` | Room features with short labels and counts. `search`, `availability` and `spaces` take `feature=780&feature=302` (must have all) |
| `GET /api/insights` | Per library, for tomorrow's part of the year: "Book at least 2 days ahead", by time of day, plus cancellation rate and release time |
| `GET /api/insights/curve?location_id=&band=&people=` | Estimated share still free *h* hours ahead, with its pessimistic bound and sample size |
| `GET /api/insights/forecast?date=&start=&people=` | Advice for one specific day and time, and when that day opens for booking |
| `GET /api/insights/accuracy` | How well forecasts predicted past weeks they hadn't seen |
| `GET /api/insights/heatmap` | Share booked per weekday × hour |
| `GET /api/insights/release` | When new days open: how many days ahead, and at what time |
| `GET /api/health` | Whether the collector is running on schedule |
| `POST /api/polls` | Create a group poll; returns its id and an admin token |
| `GET /api/polls/{id}` | The poll, everyone's answers, the best times ranked by who's free, and which rooms fit then |
| `GET /api/polls/{id}/preview` | Title, dates and answer count only, for link previews |
| `PATCH`/`DELETE /api/polls/{id}` | The creator changes settings, closes/reopens or deletes the poll (`X-Admin-Token`) |
| `POST /api/polls/{id}/responses` | Add your name and free slots; returns an edit token |
| `PUT`/`DELETE /api/polls/{id}/responses/{rid}` | Change or remove an answer (`X-Edit-Token`, or `X-Admin-Token` to remove) |
| `PUT /api/polls/{id}/booking` | The creator marks which room they booked (`X-Admin-Token`) |

</details>

<details>
<summary><b>Database tables</b></summary>

| Table | What it holds |
|---|---|
| `locations`, `categories`, `spaces`, `features` | What exists, and the room features LibCal filters by |
| `slots` | One row per space × 30-minute slot: first seen, current status, and the window in which it was booked |
| `slot_changes` | Every transition (free→booked, cancellations, →gone) with its time window |
| `slot_stats`, `release_stats` | The rolled-up history forecasts are made from |
| `runs` | Every collector run, so gaps in the data are visible |
| `polls`, `poll_responses` | Group polls (deleted 30 days after their last day) |
| `live_cache`, `rate_limits`, `meta` | The shared LibCal cache, rate-limit counters, watermarks |

All timestamps are UTC; LibCal's Europe/London times are converted on the way in.

</details>

## License

[MIT](LICENSE)
