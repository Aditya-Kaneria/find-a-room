// Everything is displayed in UK time, wherever the viewer is.
const TZ = "Europe/London";

const timeFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const dayFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });
const longDayFmt = new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "long", day: "numeric", month: "long" });
const isoDayFmt = new Intl.DateTimeFormat("en-CA", { timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit" });

export const time = (iso: string) => timeFmt.format(new Date(iso));

/** Minutes since local midnight, for laying times out on a day track. */
export function minuteOfDay(iso: string): number {
  const [h, m] = time(iso).split(":").map(Number);
  return h * 60 + m;
}

/** "2026-12-07" for a Date or ISO string, in London. */
export const isoDay = (d: Date | string) => isoDayFmt.format(typeof d === "string" ? new Date(d) : d);

/** A YYYY-MM-DD at London noon, safe for formatting the weekday. */
const noon = (day: string) => new Date(`${day}T12:00:00Z`);

export function addDays(day: string, n: number): string {
  const d = noon(day);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export function daysBetween(from: string, to: string): string[] {
  const out: string[] = [];
  for (let d = from; d <= to && out.length < 31; d = addDays(d, 1)) out.push(d);
  return out;
}

/** "Today", "Tomorrow", or "Mon 8 Dec". */
export function dayLabel(day: string, today: string): string {
  if (day === today) return "Today";
  if (day === addDays(today, 1)) return "Tomorrow";
  return dayFmt.format(noon(day));
}

export const shortDay = (day: string) => dayFmt.format(noon(day));
export const longDay = (day: string) => longDayFmt.format(noon(day));
export const weekdayShort = (day: string) =>
  new Intl.DateTimeFormat("en-GB", { timeZone: TZ, weekday: "short" }).format(noon(day));

export function duration(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (!h) return `${m} min`;
  if (!m) return `${h} h`;
  return m === 30 ? `${h}½ h` : `${h} h ${m} min`;
}

export function ago(iso: string, now: number): string {
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  if (s < 45) return "just now";
  const m = Math.round(s / 60);
  if (m < 60) return `${m} min ago`;
  const h = Math.round(m / 60);
  if (h < 24) return `${h} h ago`;
  return `${Math.round(h / 24)} d ago`;
}

export const pct = (x: number | null | undefined) => (x == null ? "–" : `${Math.round(x * 100)}%`);

/** The names students actually use, where LibCal's are long. */
const SHORT_NAMES: Record<string, string> = {
  "Institute of Education Library": "IOE Library",
  "Royal Free Hospital Medical Library": "Royal Free Library",
  "Institute of Archaeology Library": "Archaeology Library",
  "The Joint Library of Ophthalmology": "Ophthalmology Library",
  "UCL East Library (Marshgate)": "UCL East (Marshgate)",
};

/** Library names carry LibCal suffixes like " (Group Study)"; drop them for display. */
export function libraryName(name: string): string {
  const clean = name
    .replace(/\s*\((Group Study)\)\s*$/i, "")
    .replace(/\s*-\s*UCL postgraduate student spaces only.*$/i, "");
  return SHORT_NAMES[clean] ?? clean;
}

/**
 * Room names often repeat their capacity ("Room 2 (Capacity 8)") and their
 * library ("Cruciform Hub - Hilton Study Room"); both are shown elsewhere.
 */
export function roomName(name: string, location?: string): string {
  let n = name.replace(/\s*\(Capacity \d+\)\s*$/i, "");
  const dash = n.indexOf(" - ");
  if (dash > 0) {
    const prefix = n.slice(0, dash);
    const first = prefix.split(/\s+/)[0].toLowerCase();
    if (/library$/i.test(prefix) || (location && location.toLowerCase().includes(first))) n = n.slice(dash + 3);
  }
  return n;
}
