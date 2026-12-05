# Find A Room: web app

Next.js 16 (App Router, Cache Components) + Tailwind CSS 4. It talks to the Python API through a
rewrite (`/api/*` → `API_URL`, default `http://127.0.0.1:8000`), so the browser only ever
sees one origin. On Vercel the rewrite is off: the root `vercel.json` routes `/api/*` to the
API service directly.

```bash
npm install
npm run dev        # http://localhost:3000 (start `uv run findaroom serve` too)
npm run build      # production build
```

| Page | What it does |
|---|---|
| `/` Find | Group size, length, day, time of day and library → every free block, grouped by day. Filters live in the URL, so a search can be shared. |
| `/browse` Browse | One day's timeline for every room, per library, with a live "now" line. Click a free slot to book. |
| `/insights` Insights | "Book at least X ahead" per library for the current part of UCL's year, an availability-vs-lead-time curve (with a bad-day band, by time of day and group size), a weekday × hour heatmap, cancellation and release times, and an accuracy check. Every chart has a table view. |
| `/poll/new` Plan | Start a group poll: what it's for, group size, length, which days and hours, library. Opening it from Find carries your search over. |
| `/poll/[id]` | The shared poll. Press and drag to paint your free times (saves as you go); "Everyone" shades the group's overlap; best times list rooms free then with Book links. The creator can mark the booked room, and everyone gets an "Add to calendar" file. For days UCL hasn't opened yet, a best time shows when booking should open, how fast rooms go, and a reminder to add to your calendar. |

Design tokens (colours, radii, shadows) are in `src/app/globals.css`; API types are in `src/lib/api.ts`.
