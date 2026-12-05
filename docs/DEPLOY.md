# Deploying and running Find A Room

Everything here runs on free plans: the collector on GitHub Actions, the database on Neon,
and the site plus API on Vercel.

## Running it locally

```bash
uv sync
uv run findaroom collect      # writes to data/findaroom.db (SQLite)
uv run findaroom status       # counts, recent runs, database size
uv run findaroom serve        # API on :8000; interactive docs at /docs
uv run pytest                 # SQLite; set TEST_DATABASE_URL to a throwaway Postgres to test on that
```

In a second terminal:

```bash
cd web && npm install && npm run dev   # site on http://localhost:3000
```

`next dev` proxies `/api` to the API on :8000 (see `web/next.config.ts`). Set `API_URL` to point
the site at a different API, and `DATABASE_URL` to use Postgres instead of SQLite (see
`.env.example`).

## The collector (GitHub Actions + Neon)

`.github/workflows/collect.yml` runs the collector at :07 and :37 past every hour.

1. **Create the database:** sign up at [neon.tech](https://neon.tech) (free plan), create a
   project, and copy the connection string (`postgresql://...?sslmode=require`).
2. **Push this repo** to GitHub.
3. **Add the secret:** in the repo, go to *Settings → Secrets and variables → Actions →
   New repository secret*. Name it `DATABASE_URL` and paste the Neon string as its value.
4. **Test it:** under *Actions → collect → Run workflow*, start a run. It should finish green
   in under a minute and print `ok requests=46 ...`.
5. Done. Scheduled runs start on their own. To check the data from your laptop:
   `DATABASE_URL='<neon string>' uv run findaroom status`.

**Cost:** Actions minutes are free on a public repository. On a private one, each run is
billed as 1 minute, so about 1,450 of the 2,000 free minutes a month (3,000 with the GitHub
Student Developer Pack).

**Keeping the schedule alive.** GitHub switches off scheduled workflows in a public repo after
60 days without commits. `.github/workflows/keepalive.yml` re-enables `collect.yml` (and itself)
through the API every Monday, which restarts that clock without making commits. Run it once by
hand (*Actions → keepalive → Run workflow*) after making the repo public to check it works.

**Action versions.** `astral-sh/setup-uv` publishes exact tags only (there is no moving `v10`
tag), so its version is pinned in full. Bump it occasionally.

**Storage:** raw slots are about 2.5 MB a day but are kept for only 14 days (about 35 MB).
The statistics that replace them grow by roughly 90 MB a year, so the Neon free tier (0.5 GB)
lasts years.

**Term dates.** `src/findaroom/terms.py` holds UCL's term dates. Update it once a year when UCL
publishes the next year's; days outside it fall back to "all periods".

**Schema changes.** `create_all()` adds new tables but never alters existing ones, so columns
added later are listed in `db._ADDED_COLUMNS` and added on startup if missing (currently
`polls.closed_at`). Add any future column there too.

## The site and API (Vercel)

The site and the API deploy as **one Vercel project** with two services (Vercel's Services
feature, free on the Hobby plan). `vercel.json` at the repo root defines them:

| Service | Folder | Public path |
|---|---|---|
| `api` (FastAPI, via `app.py`) | repo root | `/api/*` |
| `web` (Next.js) | `web/` | everything else |

Both share one address, so the browser calls `/api/...` on the same site. The API receives the
full path (`/api/health`), which is what its routes expect.

1. **Sign up** at [vercel.com](https://vercel.com) with GitHub, and give it access to this repo only.
2. *Add New → Project* and import the repo. Leave the root directory as `./`: Vercel reads
   `vercel.json` and sets up both services.
3. Add two environment variables:
   - `DATABASE_URL`: the Neon string, **pooled** (in Neon's *Connect* dialog, turn on connection
     pooling; the host then contains `-pooler`).
   - `RATE_LIMIT_SALT`: any long random string (e.g. from `openssl rand -hex 32`). It keeps the
     hashed client ids in the rate-limit table unguessable.
4. Deploy. Then check `https://<your address>/api/health` (it should say `"ok": true`), open
   the site and create a poll. Its share link uses that address.

`vercel.json` also runs functions in London (`lhr1`), next to Neon and UCL. After the first
deploy, confirm it under *Settings → Functions → Function Region*. It also keeps `web/`,
`tests/` and `data/` out of the API's bundle.

**Custom domain (optional).** *Settings → Domains → Add*, then follow Vercel's DNS
instructions. Share links and link previews pick up the new address automatically.

## Checks (CI)

`.github/workflows/ci.yml` runs on every push to `main` (docs-only pushes excepted) and on
pull requests:

- Python: `ruff` and the full test suite **against a real Postgres** (a service container).
- Web: lint, `next typegen` + `tsc --noEmit`, and a production build.

`next typegen` writes the route types (`PageProps`, `LayoutProps`) that `tsc` needs; a clean
checkout doesn't have them until it runs.
