# Find A Room

Find, plan and forecast UCL bookable study spaces. *(Working title. Unofficial, not affiliated with UCL.)*

UCL's booking site ([library-calendars.ucl.ac.uk](https://library-calendars.ucl.ac.uk/r)) runs on
Springshare LibCal. Find A Room reads the same public, no-login availability data its pages use.
It never logs in or books anything; booking happens on UCL's own site through deep links.

## Status

- [x] **Collector:** records every bookable space's availability every 30 minutes
- [x] **API** (FastAPI): live availability, group search, forecasts
- [x] **Web app** (Next.js): Find, Browse, Insights
- [x] **Group polls** (When2Meet-style): share a link, everyone paints their free times, see the best slots with rooms free

## How the collector works

Each run (`findaroom collect`):

1. **Discovery**, about once a day: walks every location and category page and records
   each room or seat (name, capacity, category). Currently 11 locations, 23 categories, 404 spaces.
2. **Availability:** one request per category covers the whole booking window
   (LibCal shows only about 3–4 days ahead). Every 30-minute slot is either `free` or `booked`.
3. **Diff:** compares with the stored state and writes only new slots and changes, in one
   transaction.

| Table | What it holds |
|---|---|
| `locations`, `categories`, `spaces` | What exists |
| `features` | Room features LibCal filters by (whiteboard, wheelchair accessible, …); `spaces.filter_ids` refers to them |
| `slots` | One row per space × 30-minute slot: first seen, current status, `booked_at` and `free_until` (the booking happened between these two times) |
| `slot_changes` | Every transition (free→booked, booked→free cancellations, →gone) with its time window |
| `runs` | Every collector run, so gaps in the data are visible |

All timestamps are UTC; LibCal's Europe/London times are converted on the way in.
A full run takes about 12 seconds and 23 requests, with a pause between each request.

After each run, housekeeping (`maintenance.run`) rolls finished slots up into statistics,
refreshes the accuracy check once a day, deletes expired polls and prunes rate-limit counters.

## How the forecasts work

The question is "how far ahead do I need to book?". For every finished slot, the collector
knows when it was first seen and when (if ever) it was booked, so it knows whether the slot
was still free 1 hour, 1 day, 3 days… before it started.

1. **Rollup** (`rollup.py`). Two hours after an hour of slots ends, it's counted into
   `slot_stats`: one row per day × hour × category × room size, with how many slots were
   watched and still free at each of 22 lead times (0 h to 14 days). Each hour is counted
   exactly once: a watermark in `meta` moves in the same transaction. When new days first
   appear is recorded in `release_stats`. Raw slots are deleted after 14 days.
2. **Term time** (`terms.py`). Every day is tagged with its part of UCL's year: term,
   reading week, third term (exams), holidays or closure. Rooms behave very differently in
   each. *Update `terms.py` once a year when UCL publishes the next year's dates;* days outside
   it fall back to "all periods".
3. **Estimate** (`forecast.py`). The chance a slot is still free *h* hours ahead is estimated
   for a specific library, period, time of day, weekday/weekend and room size. Small groups of
   data are unreliable, so each estimate is pulled towards its parent (all libraries → library
   → period → time of day → day type → room size), more strongly the less data it has
   (Beta-binomial shrinkage, `K = 20`). Recent weeks count more (28-day half-life).
4. **Advice.** "Book at least *h* ahead" is the longest lead time at which a slot is still
   free more than half the time **on a bad day**: the lower end of a confidence interval
   (`z = 1.28`), not the average. Nothing is shown until at least 30 finished slots back it up.
5. **Accuracy** (`backtest`). Once a day, each past week is predicted using only the weeks
   before it, then scored against what happened: the Brier score, compared with always
   guessing the overall average (skill), and a calibration table. The Insights page shows it.

## API

```bash
uv run findaroom serve          # http://127.0.0.1:8000/docs for interactive docs
```

| Endpoint | What it answers |
|---|---|
| `GET /api/search?people=5&minutes=120&earliest=09:00&latest=19:00` | Every free block that fits the group, across all libraries and every bookable day, each with a booking deep link |
| `GET /api/availability?date=2026-12-07&location_id=692` | One day's slot grid per space |
| `GET /api/locations`, `GET /api/spaces` | What exists (filter by `location_id`, `kind=room\|seat\|any`, `min_capacity`, `feature`) |
| `GET /api/features` | Room features with short labels and how many rooms and seats have each. `search`, `availability` and `spaces` take `feature=780&feature=302` (must have all) |
| `GET /api/insights` | Per library, for tomorrow's part of the year: "Book at least 2 days ahead", split by time of day, plus cancellation rate and release time |
| `GET /api/insights/curve?location_id=&band=&people=` | Estimated share still free *h* hours ahead, with its pessimistic bound and sample size |
| `GET /api/insights/forecast?date=&start=&people=` | Advice for one specific day and time, and when that day opens for booking |
| `GET /api/insights/accuracy` | How well forecasts predicted past weeks they hadn't seen |
| `GET /api/insights/heatmap` | Share booked per weekday × hour |
| `GET /api/insights/release` | When new days open: how many days ahead, and at what time |
| `GET /api/health` | Whether the collector is running on schedule |
| `POST /api/polls` | Create a group poll; returns its id and an admin token |
| `GET /api/polls/{id}` | The poll, everyone's answers, the best times ranked by who's free, and which rooms fit then |
| `POST /api/polls/{id}/responses` | Add your name and free slots; returns an edit token |
| `PUT`/`DELETE /api/polls/{id}/responses/{rid}` | Change or remove an answer (`X-Edit-Token`, or `X-Admin-Token` to remove) |
| `PUT /api/polls/{id}/booking` | The creator marks which room they booked (`X-Admin-Token`) |
| `PATCH /api/polls/{id}` | The creator changes settings, or closes/reopens the poll (`X-Admin-Token`). Answers outside new dates or hours are hidden, not deleted |
| `DELETE /api/polls/{id}` | The creator deletes the poll and its answers now (`X-Admin-Token`) |
| `GET /api/polls/{id}/preview` | Title, dates and answer count only, for link previews (no live lookups) |

**Live, but polite.** Search and availability fetch LibCal directly, so results are current.
Each category's fetch is cached for 3 minutes **in the database**, shared by every API instance
(serverless hosts run several): an instance reuses another's recent fetch, and a short lease
means only one of them asks UCL at a time. However busy the site gets, UCL sees about one
request per category every 3 minutes. If LibCal is unreachable, responses fall back to the
collector's stored data, nobody retries for a minute, and every response says which data it
used (`source`, `as_of`).

**Rate limits.** Creating polls (10 an hour, 30 a day), answering and editing are limited per
client, counted in the database so the limits hold across instances. Live reads are capped
per instance. Clients are identified by a salted hash of their IP address; raw addresses are
never stored, and counters expire within a day. Over the limit, the API answers `429` with a
`Retry-After` header.

**Forecasts are honest about sparse data.** A lead-time figure only uses slots that were
actually being watched at that lead time, and nothing is reported from fewer than 30 slots.
Until enough history exists, the advice is "Not enough data yet".

**Booking links** open the room's LibCal page on the right day (`/space/<id>?date=...`),
so you just pick the start time and sign in.

**Polls need no accounts.** The poll link is the only way in: ids are random, and the admin
and edit tokens stay in the browser that made them (only their hashes are stored). A poll
can span up to 14 days; best times count only days UCL has opened for booking as "rooms
free", and say so for days that aren't open yet. Polls and their answers are **deleted 30
days after their last day** (the collector's run does the housekeeping), and the poll page
says when.

**Schema changes.** `create_all()` adds new tables but never alters existing ones, so columns
added later are listed in `db._ADDED_COLUMNS` and added on startup if missing (currently
`polls.closed_at`). Add any future column there too.

## Running it locally

Two terminals:

```bash
uv run findaroom serve                 # API on :8000
```

```bash
cd web && npm install && npm run dev   # site on http://localhost:3000
```

See [web/README.md](web/README.md) for the frontend.

## Local development

```bash
uv sync
uv run findaroom collect      # writes to data/findaroom.db (SQLite)
uv run findaroom status       # counts and recent runs
uv run findaroom serve        # API on :8000
uv run pytest                 # SQLite; set TEST_DATABASE_URL to a throwaway Postgres to test on that
```

Set `DATABASE_URL` to use Postgres instead (see `.env.example`).

## Checks (CI)

`.github/workflows/ci.yml` runs on every push to `main` (docs-only pushes excepted) and on
pull requests: Python lint and the full test suite **against a real Postgres** (a service
container), then the web app's lint, type check and production build. While the repo is
private, each run spends about 4 of the 2,000 free Actions minutes, alongside the collector's
~1,450; on a public repo, Actions minutes are free.

## Deploying the collector (GitHub Actions + Neon)

`.github/workflows/collect.yml` runs the collector at :07 and :37 past every hour.

1. **Create the database:** sign up at [neon.tech](https://neon.tech) (free plan), create a
   project, and copy the connection string (`postgresql://...?sslmode=require`).
2. **Push this repo** to a **private** GitHub repository.
3. **Add the secret:** in the repo, go to *Settings → Secrets and variables → Actions →
   New repository secret*. Name it `DATABASE_URL` and paste the Neon string as its value.
4. **Test it:** under *Actions → collect → Run workflow*, start a run. It should finish green
   in under a minute and print `ok requests=46 ...`.
5. Done. Scheduled runs start on their own. To check the data from your laptop:
   `DATABASE_URL='<neon string>' uv run findaroom status`.

**Cost:** each run is billed as 1 minute, so about 1,450 of the 2,000 free private-repo minutes
a month. (The GitHub Student Developer Pack raises the limit to 3,000.)

**Storage:** raw slots are about 2.5 MB a day but are kept for only 14 days (about 35 MB).
The statistics that replace them grow by roughly 90 MB a year, so the Neon free tier (0.5 GB)
lasts years. `findaroom status` prints the database size.

## Hosting the app (Vercel)

The site and the API deploy as **one Vercel project** with two services (Vercel's Services
feature, in beta, free on the Hobby plan). `vercel.json` at the repo root defines them:

| Service | Folder | Public path |
|---|---|---|
| `api` (FastAPI, via `app.py`) | repo root | `/api/*` |
| `web` (Next.js) | `web/` | everything else |

Both share one address, so the browser calls `/api/...` on the same site. The API receives the
full path (`/api/health`), which is what its routes expect.

1. **Sign up** at [vercel.com](https://vercel.com) with GitHub, and give it access to this repo only.
2. *Add New → Project* and import the repo. Leave the root directory as `./`: Vercel reads
   `vercel.json` and sets up both services.
3. Add one environment variable, `DATABASE_URL`: the Neon string, **pooled** (in Neon's
   *Connect* dialog, turn on connection pooling; the host then contains `-pooler`).
   Also add `RATE_LIMIT_SALT`: any long random string (e.g. from `openssl rand -hex 32`). It
   keeps the hashed client ids in the rate-limit table unguessable.
4. Deploy. Then check `https://<your address>/api/health` (it should say `"ok": true`), open
   the site and create a poll. Its share link uses that address.

`vercel.json` also runs functions in London (`lhr1`), next to Neon and UCL. After the first
deploy, confirm it under *Settings → Functions → Function Region*. It also keeps `web/`,
`tests/` and `data/` out of the API's bundle.

Locally nothing changes: `next dev` proxies `/api` to `uv run findaroom serve` on :8000 (see
`web/next.config.ts`). Set `API_URL` to point the site at a different API.

**Good to know:** the API is public at `/api`, so anyone with the site's address can create
polls. That's fine for sharing among friends; add rate limiting before promoting it widely.
