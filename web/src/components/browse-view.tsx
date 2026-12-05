"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { type Availability, type Location, type SpaceDay, useApi } from "@/lib/api";
import { addDays, dayLabel, daysBetween, isoDay, libraryName, minuteOfDay, roomName, time } from "@/lib/format";
import { useRememberedFilters } from "@/lib/prefs";
import { FeatureFilter, parseFeatures } from "./feature-filter";
import { Freshness } from "./freshness";
import { EmptyState, ErrorNote, Field, PeopleIcon, Pill, Segmented, Select, cx } from "./ui";

const SIZES = [0, 4, 6, 8];

function useQuery() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const set = useCallback(
    (patch: Record<string, string | number | null>) => {
      const next = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(patch)) {
        if (v === null || v === "" || v === 0) next.delete(k);
        else next.set(k, String(v));
      }
      const s = next.toString();
      router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
    },
    [params, router, pathname],
  );
  return [params, set] as const;
}

/** Re-render every minute so the "now" line moves. */
function useNowMinute() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 60_000);
    return () => clearInterval(t);
  }, []);
  return now;
}

export function BrowseView() {
  const [params, set] = useQuery();
  const ready = useRememberedFilters("browse", params, set, ["kind", "size", "library", "features"]);
  const now = useNowMinute();
  const today = isoDay(new Date(now));

  const day = params.get("date") ?? today;
  const kind = params.get("kind") === "seat" ? "seat" : "room";
  const size = SIZES.includes(Number(params.get("size"))) ? Number(params.get("size")) : 0;
  const library = Number(params.get("library")) || 0;
  const features = parseFeatures(params.get("features"));

  const { data: locations } = useApi<Location[]>("/locations");
  const { data, error, isLoading } = useApi<Availability>(
    ready ? "/availability" : null,
    { date: day, kind, min_capacity: kind === "room" ? size : 0, location_id: library || null, feature: features.length ? features : null },
    120_000,
  );

  const lastDay = data?.bookable_until && data.bookable_until >= today ? data.bookable_until : addDays(today, 3);
  const libs = (locations ?? []).filter((l) => (kind === "room" ? l.rooms : l.seats) > 0);

  const groups = useMemo(() => {
    const m = new Map<number, SpaceDay[]>();
    for (const s of data?.spaces ?? []) m.set(s.space.location_id, [...(m.get(s.space.location_id) ?? []), s]);
    return [...m.values()].sort((a, b) => libraryName(a[0].space.location_name).localeCompare(libraryName(b[0].space.location_name)));
  }, [data]);

  return (
    <div className="flex flex-col gap-6">
      <section className="card flex flex-wrap gap-x-10 gap-y-5 p-5 sm:p-6" aria-label="Filters">
        <Field label="Day">
          <Segmented label="Day" value={day} onChange={(v) => set({ date: v === today ? null : v })} options={daysBetween(today, lastDay).map((d) => ({ value: d, label: dayLabel(d, today) }))} />
        </Field>
        <Field label="Show">
          <Segmented
            label="Space type"
            value={kind}
            onChange={(v) => set({ kind: v === "room" ? null : v, size: null, library: null, features: null })}
            options={[
              { value: "room", label: "Group rooms" },
              { value: "seat", label: "Single seats" },
            ]}
          />
        </Field>
        {kind === "room" && (
          <Field label="Fits">
            <Segmented label="Minimum room size" value={size} onChange={(v) => set({ size: v })} options={SIZES.map((n) => ({ value: n, label: n ? `${n}+` : "Any" }))} />
          </Field>
        )}
        <Field label="Library">
          <Select
            label="Library"
            value={library}
            onChange={(v) => set({ library: v })}
            options={[{ value: 0, label: "All libraries" }, ...libs.map((l) => ({ value: l.id, label: libraryName(l.name) }))]}
          />
        </Field>
        <Field label="Must have">
          <FeatureFilter kind={kind} value={features} onChange={(ids) => set({ features: ids.length ? ids.join(",") : null })} />
        </Field>
      </section>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Freshness data={data} />
        <Legend />
      </div>

      {error ? (
        <ErrorNote error={error} />
      ) : (isLoading || !ready) && !data ? (
        <TimelineSkeleton />
      ) : groups.length === 0 ? (
        <EmptyState title="Nothing bookable that day">Try another day, or fewer filters.</EmptyState>
      ) : (
        groups.map((spaces) => (
          <LibraryTimeline key={spaces[0].space.location_id} spaces={spaces} isToday={day === today} now={now} />
        ))
      )}
    </div>
  );
}

function Legend() {
  return (
    <div className="flex items-center gap-4 text-xs text-ink-2">
      <span className="flex items-center gap-1.5">
        <span className="size-3 rounded-[4px] bg-free-soft ring-1 ring-free/30 ring-inset" /> Free
      </span>
      <span className="flex items-center gap-1.5">
        <span className="hatch size-3 rounded-[4px]" /> Booked
      </span>
      <span className="flex items-center gap-1.5">
        <span className="size-3 rounded-[4px] border border-dashed border-line-strong" /> Closed
      </span>
    </div>
  );
}

const ROW_LABEL = "minmax(120px, 230px)";

function LibraryTimeline({ spaces, isToday, now }: { spaces: SpaceDay[]; isToday: boolean; now: number }) {
  const name = spaces[0].space.location_name;
  const all = spaces.flatMap((s) => s.slots);
  const lo = Math.floor(Math.min(...all.map((s) => minuteOfDay(s.start))) / 60) * 60;
  const hi = Math.ceil(Math.max(...all.map((s) => minuteOfDay(s.end) || 1440)) / 60) * 60;
  const cols = (hi - lo) / 30;
  const hours = Array.from({ length: (hi - lo) / 60 }, (_, i) => lo / 60 + i);

  const nowMin = minuteOfDay(new Date(now).toISOString());
  const showNow = isToday && nowMin >= lo && nowMin < hi;
  const freeNow = isToday
    ? spaces.filter((s) => s.slots.some((x) => x.status === "free" && minuteOfDay(x.start) <= nowMin && nowMin < (minuteOfDay(x.end) || 1440))).length
    : null;

  const sorted = [...spaces].sort((a, b) => a.space.capacity - b.space.capacity || a.space.name.localeCompare(b.space.name, undefined, { numeric: true }));
  const grid = { gridTemplateColumns: `${ROW_LABEL} repeat(${cols}, minmax(14px, 1fr))` };

  return (
    <section className="card rise overflow-hidden" aria-label={libraryName(name)}>
      <header className="flex flex-wrap items-baseline justify-between gap-2 px-5 pt-5 pb-3 sm:px-6">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">{libraryName(name)}</h2>
          {/postgraduate/i.test(name) && <Pill tone="sun">Postgrads only</Pill>}
        </div>
        <p className="text-sm text-ink-3">
          {freeNow !== null ? (
            <>
              <span className="font-semibold text-ink">{freeNow}</span> of {spaces.length} free now
            </>
          ) : (
            `${spaces.length} ${spaces[0].space.kind === "seat" ? "seats" : "rooms"}`
          )}
        </p>
      </header>

      <div className="overflow-x-auto px-5 pb-5 sm:px-6">
        <div className="relative min-w-[640px]">
          {/* Hour labels */}
          <div className="grid items-end pb-1.5 text-[11px] text-ink-3 tabular" style={grid}>
            <span />
            {hours.map((h) => (
              <span key={h} className="col-span-2 border-l border-line pl-1">
                {String(h % 24).padStart(2, "0")}
              </span>
            ))}
          </div>

          <div className="relative flex flex-col gap-1.5">
            {sorted.map((s) => (
              <Row key={s.space.id} day={s} lo={lo} cols={cols} grid={grid} />
            ))}
            {showNow && (
              // Same grid as the rows, so the line lands exactly on the time axis.
              <div className="pointer-events-none absolute inset-0 grid gap-x-[3px]" style={grid} aria-hidden>
                <span />
                <div className="relative" style={{ gridColumn: "2 / -1" }}>
                  <div
                    className="absolute -top-1 -bottom-1 z-10 w-0.5 -translate-x-1/2 rounded-full bg-coral"
                    style={{ left: `${((nowMin - lo) / (hi - lo)) * 100}%` }}
                  >
                    <span className="absolute -top-1 -left-[3px] size-2 rounded-full bg-coral" />
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </section>
  );
}

function Row({ day, lo, cols, grid }: { day: SpaceDay; lo: number; cols: number; grid: React.CSSProperties }) {
  const { space } = day;
  const cells: (SpaceDay["slots"][number] | null)[] = Array(cols).fill(null);
  for (const s of day.slots) {
    const i = (minuteOfDay(s.start) - lo) / 30;
    if (i >= 0 && i < cols) cells[i] = s;
  }
  return (
    <div className="grid items-center gap-x-[3px]" style={grid}>
      <div className="flex min-w-0 items-center gap-2 pr-3">
        <span className="truncate text-sm font-medium" title={space.name}>
          {roomName(space.name, space.location_name)}
        </span>
        {space.kind === "room" && (
          <span className="flex shrink-0 items-center gap-0.5 text-xs text-ink-3">
            <PeopleIcon className="size-3" />
            {space.capacity}
          </span>
        )}
      </div>
      {cells.map((c, i) =>
        c === null ? (
          <span key={i} className="h-7 rounded-[5px] border border-dashed border-line" />
        ) : c.status === "free" ? (
          <a
            key={i}
            href={day.booking_url}
            target="_blank"
            rel="noopener noreferrer"
            title={`${roomName(space.name, space.location_name)} · free ${time(c.start)}–${time(c.end)} · click to book on UCL`}
            className="h-7 rounded-[5px] bg-free-soft ring-1 ring-free/25 transition ring-inset hover:bg-free hover:ring-free"
          />
        ) : (
          <span key={i} title={`${time(c.start)}–${time(c.end)} booked`} className={cx("hatch h-7 rounded-[5px]")} />
        ),
      )}
    </div>
  );
}

function TimelineSkeleton() {
  return (
    <div className="card flex flex-col gap-2 p-6">
      <div className="skeleton mb-3 h-6 w-48" />
      {Array.from({ length: 5 }, (_, i) => (
        <div key={i} className="skeleton h-7 w-full" />
      ))}
    </div>
  );
}
