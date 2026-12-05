"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { type Accuracy, type CurvePoint, type HeatCell, type Health, type Insight, useApi } from "@/lib/api";
import { libraryName, longDay, pct } from "@/lib/format";
import { AvailabilityCurve, BusyHeatmap, CalibrationChart, CurveTable, HeatTable } from "./charts";
import { ErrorNote, Segmented, cx } from "./ui";

const BAND_LABEL: Record<string, string> = { morning: "Mornings", afternoon: "Afternoons", evening: "Evenings", night: "Nights" };
const WEEK_OF_SLOTS = 30;

export function InsightsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();

  const { data: insights, error } = useApi<Insight[]>("/insights");
  const { data: health } = useApi<Health>("/health");

  const sorted = [...(insights ?? [])].sort((a, b) => urgency(b) - urgency(a) || a.location_name.localeCompare(b.location_name));
  const ready = sorted.filter((i) => i.book_by_hours !== null);
  const selectedId = Number(params.get("library")) || sorted[0]?.location_id || 0;
  const selected = insights?.find((i) => i.location_id === selectedId);

  const select = (id: number) => router.replace(`${pathname}?library=${id}`, { scroll: false });

  if (error) return <ErrorNote error={error} />;
  if (!insights) return <div className="card skeleton h-80" />;

  return (
    <div className="flex flex-col gap-8">
      {ready.length === 0 && <Collecting health={health} insights={insights} />}

      <section aria-label="By library" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {sorted.map((i, n) => (
            <LibraryCard key={i.location_id} insight={i} selected={i.location_id === selectedId} onSelect={() => select(i.location_id)} delay={n * 30} />
          ))}
      </section>

      {selected && <Detail insight={selected} />}

      <AccuracySection />
    </div>
  );
}

/** Compact form for the per-time-of-day rows. */
function shortAdvice(h: number | null) {
  if (h === null) return "–";
  if (h === -1) return "As soon as it opens";
  if (h === 0) return "On the day";
  if (h % 24 === 0) return `${h / 24} day${h === 24 ? "" : "s"} ahead`;
  if (h < 48) return `${h} h ahead`;
  return `${Math.ceil(h / 24)} days ahead`;
}

/** Sort key: libraries you must book furthest ahead come first. */
function urgency(i: Insight) {
  if (i.book_by_hours === null) return -2;
  if (i.book_by_hours === -1) return 10_000;
  return i.book_by_hours;
}

function Collecting({ health, insights }: { health: Health | undefined; insights: Insight[] }) {
  const since = health?.data_since;
  const watched = insights.reduce((n, i) => n + i.slots, 0);
  return (
    <section className="card relative overflow-hidden p-6 sm:p-8">
      <div aria-hidden className="absolute -top-20 -right-16 size-64 rounded-full bg-brand opacity-[0.08] blur-2xl" />
      <p className="text-[11px] font-semibold tracking-[0.08em] text-ink-3 uppercase">Learning UCL&apos;s booking patterns</p>
      <h2 className="mt-2 max-w-xl text-2xl font-semibold tracking-tight">
        First forecasts appear within a day or so, and sharpen over the following weeks.
      </h2>
      <p className="mt-3 max-w-xl text-ink-2">
        Every 30 minutes, Find A Room records which slots are free and which get booked
        {since ? <>, and has been since {longDay(since.slice(0, 10))}</> : ""}. Advice is only shown once at least {WEEK_OF_SLOTS} finished slots
        back it up, and each one tells you how much history it&apos;s based on.
      </p>
      <div className="mt-5 flex flex-wrap gap-x-8 gap-y-3">
        <Stat label="Slots tracked" value={(health?.slots ?? 0).toLocaleString("en-GB")} />
        <Stat label="Finished slots analysed" value={watched.toLocaleString("en-GB")} />
        <Stat label="Spaces watched" value={String(health?.spaces ?? "–")} />
      </div>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-2xl font-semibold tracking-tight">{value}</div>
      <div className="text-xs text-ink-3">{label}</div>
    </div>
  );
}

function LibraryCard({ insight: i, selected, onSelect, delay }: { insight: Insight; selected: boolean; onSelect: () => void; delay: number }) {
  const known = i.book_by_hours !== null;
  const bands = Object.entries(i.by_band).filter(([b, v]) => b !== "night" && v.book_by_hours !== null);
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={cx(
        "card rise flex flex-col gap-4 p-5 text-left transition hover:shadow-lift",
        selected && "ring-2 ring-accent/70",
      )}
      style={{ animationDelay: `${delay}ms` }}
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold">{libraryName(i.location_name)}</h3>
        {i.booked_share !== null && <span className="text-xs text-ink-3">{pct(i.booked_share)} booked</span>}
      </div>
      <p className={cx("text-xl leading-snug font-semibold tracking-tight", known ? "text-ink" : "text-ink-3")}>{i.advice}</p>
      {i.booked_share !== null && (
        <div className="h-1.5 w-full overflow-hidden rounded-full bg-accent-tint" aria-hidden>
          <div className="h-full rounded-full bg-brand" style={{ width: pct(i.booked_share) }} />
        </div>
      )}
      {bands.length > 0 && (
        <dl className="flex flex-col gap-1 text-sm">
          {bands.map(([b, v]) => (
            <div key={b} className="flex justify-between gap-3">
              <dt className="text-ink-3">{BAND_LABEL[b]}</dt>
              <dd className="text-right font-medium text-ink-2">{shortAdvice(v.book_by_hours)}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="mt-auto text-xs text-ink-3">
        {known ? "Based on " : ""}
        {i.slots.toLocaleString("en-GB")} finished slots{known ? "" : " so far"}
      </p>
    </button>
  );
}

const GROUPS = [
  { value: "any", label: "Any size", people: null },
  { value: "5", label: "5+ people", people: 5 },
  { value: "8", label: "8+ people", people: 8 },
];

/** Same rule as the server: longest lead at which the pessimistic estimate is over half free. */
function bookByFromCurve(points: CurvePoint[]): number | null {
  const known = points.filter((p) => p.free_low !== null).sort((a, b) => b.hours - a.hours);
  if (!known.length) return null;
  let safe: number | null = null;
  for (const p of known) {
    if (p.free_low! <= 0.5) break;
    safe = p.hours;
  }
  return safe ?? -1;
}

function Detail({ insight }: { insight: Insight }) {
  const id = insight.location_id;
  const [band, setBand] = useState<string>("all");
  const [group, setGroup] = useState<string>("any");
  const people = GROUPS.find((g) => g.value === group)?.people ?? null;
  const { data: curve } = useApi<CurvePoint[]>("/insights/curve", { location_id: id, band: band === "all" ? null : band, people });
  const { data: heat } = useApi<HeatCell[]>("/insights/heatmap", { location_id: id });
  const [tableCurve, setTableCurve] = useState(false);
  const [tableHeat, setTableHeat] = useState(false);

  const bookBy =
    people !== null
      ? curve
        ? bookByFromCurve(curve)
        : null
      : band === "all"
        ? insight.book_by_hours
        : insight.by_band[band]?.book_by_hours ?? null;
  const hasCurve = curve?.some((p) => p.free_share !== null);
  const hasHeat = heat?.some((c) => c.booked_share !== null);
  const borrowed = insight.period !== "unknown" && insight.period_slots === 0;

  return (
    <section className="flex flex-col gap-4" aria-label={`${libraryName(insight.location_name)} details`}>
      <div className="flex flex-col gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-2xl font-semibold tracking-tight">{libraryName(insight.location_name)}</h2>
            <span className="rounded-full bg-accent-tint px-2.5 py-0.5 text-xs font-medium text-accent-deep">
              Forecast for {insight.period_label.toLowerCase()}
            </span>
          </div>
          {borrowed && (
            <p className="mt-1 text-sm text-ink-3">
              No history from {insight.period_label.toLowerCase()} yet, so this borrows from the rest of the year.
            </p>
          )}
          <ul className="mt-2 flex flex-col gap-1 text-ink-2">
            {insight.release_days_ahead != null && insight.release_hour != null && (
              <li>
                New days open <strong className="font-semibold text-ink">{insight.release_days_ahead} days ahead</strong>, around{" "}
                <strong className="font-semibold text-ink">{String(insight.release_hour).padStart(2, "0")}:00</strong>.
              </li>
            )}
            {insight.cancel_share != null && insight.cancel_share >= 0.05 && (
              <li>
                <strong className="font-semibold text-ink">{pct(insight.cancel_share)}</strong> of bookings get cancelled, so a full day is
                worth checking again on the morning.
              </li>
            )}
          </ul>
        </div>
        <div className="flex flex-wrap gap-2">
          <Segmented
            size="sm"
            label="Time of day"
            value={band}
            onChange={setBand}
            options={[
              { value: "all", label: "All day" },
              { value: "morning", label: "Morning" },
              { value: "afternoon", label: "Afternoon" },
              { value: "evening", label: "Evening" },
            ]}
          />
          <Segmented size="sm" label="Group size" value={group} onChange={setGroup} options={GROUPS.map(({ value, label }) => ({ value, label }))} />
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-[3fr_2fr]">
        <ChartCard
          title="How fast rooms go"
          subtitle="Share of slots still free, by how long before they start. The shaded band reaches down to a bad day, which the advice plans for."
          table={tableCurve}
          onTable={setTableCurve}
          empty={!hasCurve}
        >
          {curve && (tableCurve ? <CurveTable points={curve} /> : <AvailabilityCurve points={curve} bookBy={bookBy} />)}
        </ChartCard>
        <ChartCard title="Busiest times" subtitle="Share of slots booked by the time they start" table={tableHeat} onTable={setTableHeat} empty={!hasHeat}>
          {heat && (tableHeat ? <HeatTable cells={heat} /> : <BusyHeatmap cells={heat} />)}
        </ChartCard>
      </div>
    </section>
  );
}

/** How well past forecasts held up on weeks the model hadn't seen. */
function AccuracySection() {
  const { data } = useApi<Accuracy>("/insights/accuracy");
  if (!data) return null;
  const ready = data.weeks > 0 && data.skill !== null && data.brier !== null && data.baseline_brier !== null;
  return (
    <section className="card grid gap-6 p-5 sm:p-6 md:grid-cols-[3fr_2fr]" aria-labelledby="accuracy-title">
      <div>
        <h2 id="accuracy-title" className="text-lg font-semibold">
          How accurate is this?
        </h2>
        {ready ? (
          <>
            <p className="mt-2 max-w-xl text-ink-2">
              Every day, Find A Room re-runs its forecasts for each past week using only the data it had before that week, then checks
              them against what really happened.
            </p>
            <div className="mt-4 flex flex-wrap gap-x-8 gap-y-3">
              <Stat label="Weeks checked" value={String(data.weeks)} />
              <Stat label="Predictions checked" value={(data.predictions ?? 0).toLocaleString("en-GB")} />
              <Stat label="Better than a flat guess" value={pct(Math.max(0, data.skill!))} />
            </div>
            <p className="mt-4 max-w-xl text-sm text-ink-3">
              Error score (Brier) {data.brier!.toFixed(3)}, against {data.baseline_brier!.toFixed(3)} for always guessing the overall average.
              Lower is better. The chart shows, for forecasts that said a slot had a given chance of still being free, how often it really was.
            </p>
          </>
        ) : (
          <p className="mt-2 max-w-xl text-ink-2">
            Not enough history yet. After about three weeks, forecasts start being checked against weeks they haven&apos;t seen, and the
            results show up here.
          </p>
        )}
      </div>
      {ready && data.calibration.length > 0 && <CalibrationChart bins={data.calibration} />}
    </section>
  );
}

function ChartCard({
  title,
  subtitle,
  table,
  onTable,
  empty,
  children,
}: {
  title: string;
  subtitle: string;
  table: boolean;
  onTable: (v: boolean) => void;
  empty: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="card flex flex-col gap-4 p-5 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold">{title}</h3>
          <p className="text-sm text-ink-3">{subtitle}</p>
        </div>
        {!empty && (
          <button onClick={() => onTable(!table)} className="shrink-0 rounded-full bg-sunken px-3 py-1 text-xs font-medium text-ink-2 hover:text-ink">
            {table ? "Chart" : "Table"}
          </button>
        )}
      </div>
      {empty ? (
        <div className="grid min-h-48 place-items-center rounded-2xl border border-dashed border-line-strong text-sm text-ink-3">Not enough data yet</div>
      ) : (
        children
      )}
    </div>
  );
}
