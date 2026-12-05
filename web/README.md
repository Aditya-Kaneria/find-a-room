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
| `/insights` Insights | "Book at least X ahead" per library, an availability-vs-lead-time curve and a weekday × hour heatmap, each with a table view. |
| `/poll/new` Plan | Start a group poll: what it's for, group size, length, which days and hours, library. Opening it from Find carries your search over. |
| `/poll/[id]` | The shared poll. Press and drag to paint your free times (saves as you go); "Everyone" shades the group's overlap; best times list rooms free then with Book links. The creator can mark the booked room, and everyone gets an "Add to calendar" file. |

Design tokens (colours, radii, shadows) are in `src/app/globals.css`; API types are in `src/lib/api.ts`.
