// Types mirror the FastAPI response models in src/findaroom/api.py.
// Times are ISO strings with a Europe/London offset.

import useSWR from "swr";

export type Kind = "room" | "seat" | "any";

export interface Space {
  id: number;
  name: string;
  capacity: number;
  kind: "room" | "seat";
  location_id: number;
  location_name: string;
  category_id: number;
  category_name: string;
  url: string;
  features: number[];
}

export interface Feature {
  id: number;
  name: string; // LibCal's full name
  label: string; // short, for chips
  rooms: number;
  seats: number;
}

/** Feature id -> short label, for badges on cards. */
export function useFeatureLabels(): Record<number, string> {
  const { data } = useApi<Feature[]>("/features");
  return Object.fromEntries((data ?? []).map((f) => [f.id, f.label]));
}

export interface Slot {
  start: string;
  end: string;
  status: string; // "free" | "booked" | other LibCal states
}

export interface Freshness {
  as_of: string | null;
  source: "live" | "stored" | "mixed" | "none";
  bookable_until: string | null; // YYYY-MM-DD
}

export interface SpaceDay {
  space: Space;
  booking_url: string;
  slots: Slot[];
  free_minutes: number;
}

export interface Availability extends Freshness {
  date: string;
  spaces: SpaceDay[];
}

export interface Block {
  space: Space;
  start: string;
  end: string;
  minutes: number;
  booking_url: string;
}

export interface SearchResult extends Freshness {
  people: number;
  minutes: number;
  date_from: string;
  date_to: string;
  count: number;
  results: Block[];
}

export interface Location {
  id: number;
  name: string;
  rooms: number;
  seats: number;
  max_capacity: number;
  categories: { id: number; name: string; kind: "room" | "seat"; spaces: number }[];
}

export interface Health {
  ok: boolean;
  last_run: string | null;
  last_run_ok: boolean | null;
  data_since: string | null;
  spaces: number;
  slots: number;
}

export interface Band {
  slots: number;
  booked_share: number | null;
  book_by_hours: number | null;
  advice: string;
}

export interface Insight {
  location_id: number;
  location_name: string;
  kind: string;
  slots: number;
  data_since: string | null;
  booked_share: number | null;
  book_by_hours: number | null;
  advice: string;
  by_band: Record<string, Band>;
  /** Part of the academic year the advice is for (tomorrow's). */
  period: string;
  period_label: string;
  /** History from that same period; 0 means the advice borrows from other periods. */
  period_slots: number;
  cancel_share: number | null;
  release_days_ahead: number | null;
  release_hour: number | null;
}

export interface CurvePoint {
  hours: number;
  free_share: number | null;
  /** Pessimistic bound: free at least this often, with some confidence. */
  free_low: number | null;
  sample: number;
}

export interface Accuracy {
  weeks: number;
  predictions: number | null;
  brier: number | null;
  baseline_brier: number | null;
  skill: number | null;
  calibration: { lo: number; hi: number; predicted: number; observed: number; n: number }[];
  computed_on: string | null;
}

export interface Forecast {
  date: string;
  period: string;
  period_label: string;
  book_by_hours: number | null;
  advice: string;
  free_now: number | null;
  /** When the day opens for booking, if it isn't open yet (UTC ISO). */
  opens_at: string | null;
}

export interface HeatCell {
  weekday: number;
  hour: number;
  slots: number;
  booked_share: number | null;
}

export interface Release {
  slots: number;
  days_ahead?: number | null;
  hour?: number | null;
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function fetcher<T>(url: string): Promise<T> {
  const r = await fetch(url);
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const body = await r.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {}
    throw new ApiError(r.status, detail || "Request failed");
  }
  return r.json();
}

type Params = Record<string, string | number | (string | number)[] | null | undefined>;

export function apiUrl(path: string, params: Params = {}): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === null || v === undefined || v === "") continue;
    for (const item of Array.isArray(v) ? v : [v]) q.append(k, String(item));
  }
  const s = q.toString();
  return `/api${path}${s ? `?${s}` : ""}`;
}

/** SWR keyed by URL; `null` path skips the request. */
export function useApi<T>(path: string | null, params: Params = {}, refreshMs = 0) {
  return useSWR<T, ApiError>(path ? apiUrl(path, params) : null, fetcher, {
    keepPreviousData: true,
    revalidateOnFocus: true,
    refreshInterval: refreshMs,
    shouldRetryOnError: false,
  });
}

// --------------------------------------------------------------------------- group polls

export interface PollAnswer {
  id: number;
  name: string;
  available: string[]; // slot keys "YYYY-MM-DDTHH:MM" (London)
}

export interface PollOption {
  start: string; // slot key
  end: string;
  free: string[];
  missing: string[];
  bookable: boolean;
  room_count: number;
  rooms: { space: Space; booking_url: string }[];
}

export interface Poll extends Freshness {
  id: string;
  title: string;
  people: number;
  minutes: number;
  date_from: string;
  date_to: string;
  earliest: string;
  latest: string;
  location_ids: number[];
  days: string[];
  times: string[];
  answers: PollAnswer[];
  options: PollOption[];
  rooms_free: Record<string, number>;
  booking: { space: Space; start: string; end: string; booking_url: string } | null;
  expires_on: string; // YYYY-MM-DD: the poll and its answers are deleted after this day
  closed: boolean; // the creator stopped new answers
}

export interface PollInput {
  title: string;
  people: number;
  minutes: number;
  date_from: string;
  date_to: string;
  earliest: string;
  latest: string;
  location_ids: number[];
}

/** POST/PUT/PATCH/DELETE with JSON; throws ApiError with the API's message. */
export async function send<T = void>(
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  headers: Record<string, string> = {},
): Promise<T> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...headers },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) {
    let detail = r.statusText;
    try {
      const b = await r.json();
      detail = typeof b.detail === "string" ? b.detail : (b.detail?.[0]?.msg ?? detail);
    } catch {}
    throw new ApiError(r.status, detail);
  }
  return (r.status === 204 ? undefined : await r.json()) as T;
}

/* Tokens live only in this browser. Losing them just means you can't edit
   that answer any more; nothing secret is exposed. */
export interface MyAnswer {
  id: number;
  token: string;
  name: string;
}

export const pollStore = {
  admin(pollId: string): string | null {
    return localStorage.getItem(`findaroom:poll-admin:${pollId}`);
  },
  setAdmin(pollId: string, token: string) {
    localStorage.setItem(`findaroom:poll-admin:${pollId}`, token);
  },
  mine(pollId: string): MyAnswer | null {
    try {
      return JSON.parse(localStorage.getItem(`findaroom:poll-answer:${pollId}`) ?? "null");
    } catch {
      return null;
    }
  },
  setMine(pollId: string, a: MyAnswer | null) {
    if (a) localStorage.setItem(`findaroom:poll-answer:${pollId}`, JSON.stringify(a));
    else localStorage.removeItem(`findaroom:poll-answer:${pollId}`);
  },
};
