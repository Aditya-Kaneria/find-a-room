"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";
import { type Location, type SearchResult, useApi } from "@/lib/api";
import { addDays, dayLabel, daysBetween, isoDay, libraryName, longDay } from "@/lib/format";
import { useRememberedFilters } from "@/lib/prefs";
import { BlockCard, BlockCardSkeleton } from "./block-card";
import { FeatureFilter, parseFeatures } from "./feature-filter";
import { Freshness } from "./freshness";
import { EmptyState, ErrorNote, Field, PeopleIcon, Segmented, Select, Stepper } from "./ui";

const DURATIONS = [60, 90, 120, 180, 240];
const TIMES = {
  // 24-hour spaces would otherwise offer "00:00–12:00"; nobody plans a meeting at 3am.
  any: { label: "Any time", earliest: "07:00", latest: null, hint: "07:00–midnight" },
  morning: { label: "Morning", earliest: "08:00", latest: "12:00", hint: "08:00–12:00" },
  afternoon: { label: "Afternoon", earliest: "12:00", latest: "17:00", hint: "12:00–17:00" },
  evening: { label: "Evening", earliest: "17:00", latest: "23:00", hint: "17:00–23:00" },
} as const;
type TimeKey = keyof typeof TIMES;
type SortKey = "soonest" | "longest" | "fit";

const PER_DAY = 6;

/** Search state lives in the URL, so a search can be bookmarked or sent to the group. */
function useQueryState() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const set = useCallback(
    (patch: Record<string, string | number | null>) => {
      const next = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(patch)) {
        if (v === null || v === "") next.delete(k);
        else next.set(k, String(v));
      }
      const s = next.toString();
      router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
    },
    [params, router, pathname],
  );
  return [params, set] as const;
}

export function FindView() {
  const [params, set] = useQueryState();
  const ready = useRememberedFilters("find", params, set, ["people", "minutes", "time", "library", "sort", "features"]);
  const today = isoDay(new Date());

  const people = clamp(Number(params.get("people")) || 4, 1, 20);
  const minutes = DURATIONS.includes(Number(params.get("minutes"))) ? Number(params.get("minutes")) : 120;
  const day = params.get("day") ?? "any";
  const timeKey = (params.get("time") as TimeKey) in TIMES ? (params.get("time") as TimeKey) : "any";
  const library = Number(params.get("library")) || 0;
  const features = parseFeatures(params.get("features"));
  const sort = (["soonest", "longest", "fit"].includes(params.get("sort") ?? "") ? params.get("sort") : "soonest") as SortKey;

  const { data: locations } = useApi<Location[]>("/locations");
  const t = TIMES[timeKey];
  const { data, error, isLoading, isValidating } = useApi<SearchResult>(
    ready ? "/search" : null,
    {
      people,
      minutes,
      date_from: day === "any" ? today : day,
      date_to: day === "any" ? addDays(today, 14) : day,
      earliest: t.earliest,
      latest: t.latest,
      location_id: library || null,
      feature: features.length ? features : null,
      limit: 1000,
    },
    120_000,
  );

  const lastDay = data?.bookable_until && data.bookable_until >= today ? data.bookable_until : addDays(today, 3);
  const dayOptions = [{ value: "any", label: "Any day" }, ...daysBetween(today, lastDay).map((d) => ({ value: d, label: dayLabel(d, today) }))];

  const sorted = useMemo(() => sortBlocks(data?.results ?? [], sort, people), [data, sort, people]);
  const byDay = useMemo(() => {
    const groups = new Map<string, typeof sorted>();
    for (const b of sorted) {
      const d = isoDay(b.start);
      groups.set(d, [...(groups.get(d) ?? []), b]);
    }
    return [...groups.entries()].sort(([a], [b]) => a.localeCompare(b));
  }, [sorted]);

  const rooms = new Set(sorted.map((b) => b.space.id)).size;
  const libraries = new Set(sorted.map((b) => b.space.location_id)).size;
  const roomLocations = (locations ?? []).filter((l) => l.rooms > 0);
  const biggest = Math.max(0, ...roomLocations.map((l) => l.max_capacity));

  return (
    <div className="flex flex-col gap-8">
      {/* Search */}
      <section className="card relative overflow-hidden p-5 sm:p-7" aria-label="Search">
        <div className="flex flex-wrap gap-x-10 gap-y-6">
          <Field label="Group size">
            <Stepper value={people} min={1} max={Math.max(biggest, 8)} onChange={(v) => set({ people: v })} label="people" unit={(n) => (n === 1 ? "person" : "people")} />
          </Field>
          <Field label="How long">
            <Segmented
              label="Meeting length"
              value={minutes}
              onChange={(v) => set({ minutes: v })}
              options={DURATIONS.map((m) => ({ value: m, label: m % 60 ? `${Math.floor(m / 60)}½ h` : `${m / 60} h` }))}
            />
          </Field>
          <Field label="When">
            <Segmented label="Day" value={day} onChange={(v) => set({ day: v === "any" ? null : v })} options={dayOptions} />
          </Field>
          <Field label="Time of day">
              <Segmented
                label="Time of day"
                value={timeKey}
                onChange={(v) => set({ time: v === "any" ? null : v })}
                options={Object.entries(TIMES).map(([k, v]) => ({ value: k as TimeKey, label: v.label, hint: v.hint }))}
              />
            </Field>
            <Field label="Library">
              <Select
                label="Library"
                value={library}
                onChange={(v) => set({ library: v || null })}
                options={[{ value: 0, label: "All libraries" }, ...roomLocations.map((l) => ({ value: l.id, label: libraryName(l.name) }))]}
              />
            </Field>
            <Field label="Must have">
              <FeatureFilter kind="room" value={features} onChange={(ids) => set({ features: ids.length ? ids.join(",") : null })} />
            </Field>
        </div>
        {isValidating && <div className="absolute inset-x-0 bottom-0 h-0.5 animate-pulse bg-brand" aria-hidden />}
      </section>

      {/* Summary */}
      {error ? (
        <ErrorNote error={error} />
      ) : (
        <section className="flex flex-col gap-4" aria-live="polite">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              {(isLoading || !ready) && !data ? (
                <div className="skeleton h-9 w-72" />
              ) : (
                <h2 className="text-3xl font-semibold tracking-tight">
                  {sorted.length ? (
                    <>
                      <span className="text-brand">{rooms}</span> {rooms === 1 ? "room" : "rooms"} free
                      <span className="text-ink-3"> in {libraries} {libraries === 1 ? "library" : "libraries"}</span>
                    </>
                  ) : (
                    "Nothing free"
                  )}
                </h2>
              )}
              <div className="mt-2">
                <Freshness data={data} />
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-3">
            <Link
              href={`/poll/new?${new URLSearchParams({ people: String(people), minutes: String(minutes), ...(day !== "any" ? { day } : {}), ...(timeKey !== "any" ? { time: timeKey } : {}), ...(library ? { library: String(library) } : {}) })}`}
              className="inline-flex items-center gap-2 rounded-full bg-inverse px-4 py-2 text-sm font-semibold text-on-inverse transition hover:opacity-90"
            >
              <PeopleIcon /> Plan with your group
            </Link>
            {sorted.length > 1 && (
              <Segmented
                size="sm"
                label="Sort results"
                value={sort}
                onChange={(v) => set({ sort: v === "soonest" ? null : v })}
                options={[
                  { value: "soonest", label: "Soonest" },
                  { value: "longest", label: "Longest" },
                  { value: "fit", label: "Best fit", hint: "Rooms closest to your group size first" },
                ]}
              />
            )}
            </div>
          </div>

          {(isLoading || !ready) && !data ? (
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 6 }, (_, i) => (
                <BlockCardSkeleton key={i} />
              ))}
            </div>
          ) : sorted.length === 0 ? (
            <EmptyState title={`No room fits ${people} ${people === 1 ? "person" : "people"} for ${minutes / 60} h then`}>
              {people > biggest && biggest > 0 ? (
                <>The biggest bookable room holds {biggest}. Try splitting the group.</>
              ) : (
                <>
                  Try a shorter meeting, another day, or any time of day{features.length ? ", or fewer must-haves" : ""}. Rooms often free up when people cancel.
                </>
              )}
            </EmptyState>
          ) : (
            <div className="flex flex-col gap-8">
              {byDay.map(([d, blocks]) => (
                <DayGroup key={d} day={d} today={today} blocks={blocks} people={people} />
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function DayGroup({ day, today, blocks, people }: { day: string; today: string; blocks: SearchResult["results"]; people: number }) {
  const [open, setOpen] = useState(false);
  const shown = open ? blocks : blocks.slice(0, PER_DAY);
  return (
    <div className="flex flex-col gap-3">
      <h3 className="flex items-baseline gap-2">
        <span className="text-lg font-semibold">{dayLabel(day, today)}</span>
        <span className="text-sm text-ink-3">
          {day === today || day === addDays(today, 1) ? `${longDay(day)} · ` : ""}
          {blocks.length} {blocks.length === 1 ? "option" : "options"}
        </span>
      </h3>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((b, i) => (
          <BlockCard key={`${b.space.id}-${b.start}`} block={b} people={people} delay={Math.min(i, 8) * 30} />
        ))}
      </div>
      {blocks.length > PER_DAY && (
        <button onClick={() => setOpen(!open)} className="self-start rounded-full px-1 text-sm font-medium text-accent-deep hover:underline">
          {open ? "Show fewer" : `Show all ${blocks.length}`}
        </button>
      )}
    </div>
  );
}

function sortBlocks(blocks: SearchResult["results"], sort: SortKey, people: number) {
  const copy = [...blocks];
  if (sort === "longest") copy.sort((a, b) => b.minutes - a.minutes || a.start.localeCompare(b.start));
  if (sort === "fit")
    copy.sort((a, b) => a.space.capacity - people - (b.space.capacity - people) || a.start.localeCompare(b.start));
  return copy; // "soonest" is the API's order
}

function clamp(n: number, lo: number, hi: number) {
  return Math.min(hi, Math.max(lo, n));
}
