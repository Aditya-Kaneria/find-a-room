# Portfolio and GitHub copy

Ready-to-paste text for the repo page, a portfolio card and a CV.

## GitHub repo settings

- **Description:** Find a free UCL study room for your group, forecast how far ahead to book, and agree on a time with group polls.
- **Website:** https://find-a-room-api.vercel.app
- **Topics:** `ucl` `study-rooms` `fastapi` `nextjs` `postgres` `forecasting` `github-actions` `vercel` `python` `typescript`
- **Social preview** (Settings → General → Social preview): `docs/social-preview.png` (1280 × 640)

## Portfolio card

**Find A Room**
Room search, booking forecasts and group polls for UCL's 400+ bookable study spaces.

- A scheduled collector records every room's availability every 30 minutes, keeping the full history of when each slot was booked.
- Forecasts "how far ahead to book" per library, part of term, time of day and group size, using Beta-binomial shrinkage and a pessimistic confidence bound, and backtests itself weekly.
- Live search across all libraries, with a Postgres-backed shared cache so UCL sees one request per category every 3 minutes however busy the site gets.
- Account-free When2Meet-style polls that rank times by who's free and which rooms are free then.

Python · FastAPI · PostgreSQL · Next.js · TypeScript · Tailwind · GitHub Actions · Vercel

[Live](https://find-a-room-api.vercel.app) · [Code](https://github.com/Aditya-Kaneria/find-a-room)

## CV bullet points

- Built and deployed Find A Room, a full-stack app (Python/FastAPI, Next.js, PostgreSQL) for searching, forecasting and coordinating bookings of UCL's 400+ study spaces.
- Designed a data pipeline on GitHub Actions that records availability every 30 minutes and rolls it up exactly once into statistics, keeping storage growth to about 90 MB a year.
- Built a forecasting model (Beta-binomial shrinkage, recency weighting, confidence bounds) with an automated backtest measuring Brier skill and calibration.
- Made a public, account-free API safe to share: database-backed rate limits with salted IP hashes, hashed access tokens, automatic data expiry, and a shared cache that bounds load on the upstream site.
