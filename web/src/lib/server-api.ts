// Server-side reads from the Python API (link previews). The browser uses
// relative /api URLs; the server needs an absolute one.

export interface PollPreview {
  id: string;
  title: string;
  people: number;
  minutes: number;
  date_from: string;
  date_to: string;
  answers: number;
  closed: boolean;
}

function apiBase(): string {
  if (process.env.API_URL) return process.env.API_URL;
  if (process.env.VERCEL) {
    // Production uses its public address; previews their own deployment.
    const host =
      process.env.VERCEL_ENV === "production" ? process.env.VERCEL_PROJECT_PRODUCTION_URL : process.env.VERCEL_URL;
    return `https://${host}`;
  }
  return "http://127.0.0.1:8000";
}

/** A poll's title and dates, or null if it doesn't exist or the API is slow. */
export async function getPollPreview(id: string): Promise<PollPreview | null> {
  if (!/^[A-Za-z0-9_-]{1,32}$/.test(id)) return null;
  try {
    const res = await fetch(`${apiBase()}/api/polls/${id}/preview`, { signal: AbortSignal.timeout(2500) });
    return res.ok ? ((await res.json()) as PollPreview) : null;
  } catch {
    return null;
  }
}
