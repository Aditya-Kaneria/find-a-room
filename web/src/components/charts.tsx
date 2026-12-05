"use client";

import { useMemo, useRef, useState } from "react";
import type { Accuracy, CurvePoint, HeatCell } from "@/lib/api";
import { pct } from "@/lib/format";

/* Sequential ramp for "how booked": one hue (the brand orange), light → dark,
   lightness strictly decreasing so order reads without hue. */
// CSS variables (globals.css), so the dark theme can re-step them.
export const RAMP = [0, 1, 2, 3, 4, 5, 6].map((i) => `var(--ramp-${i})`);
const INK_3 = "var(--color-ink-3)";
const GRID = "var(--color-line)";
const RING = "var(--color-surface)"; // gap around markers
const LINE = "#f2622e";

export function rampColor(share: number) {
  return RAMP[Math.min(RAMP.length - 1, Math.floor(share * RAMP.length))];
}

function leadLabel(h: number) {
  if (h === 0) return "At start";
  if (h < 24) return `${h} h before`;
  const d = h / 24;
  return `${Number.isInteger(d) ? d : d.toFixed(1)} day${d === 1 ? "" : "s"} before`;
}

/**
 * "Share of slots still free, h hours before they start". The x-axis runs
 * from far ahead (left) to the start time (right), the way time passes.
 */
export function AvailabilityCurve({ points, bookBy }: { points: CurvePoint[]; bookBy: number | null }) {
  const known = points.filter((p) => p.free_share !== null) as (CurvePoint & { free_share: number })[];
  const [hover, setHover] = useState<number | null>(null);
  const ref = useRef<SVGSVGElement>(null);

  const W = 520;
  const H = 230;
  const pad = { l: 44, r: 14, t: 22, b: 30 };
  const maxH = Math.max(24, ...known.map((p) => p.hours));
  const x = (h: number) => pad.l + ((maxH - h) / maxH) * (W - pad.l - pad.r);
  const y = (v: number) => pad.t + (1 - v) * (H - pad.t - pad.b);

  const path = known
    .slice()
    .sort((a, b) => b.hours - a.hours)
    .map((p, i) => `${i ? "L" : "M"}${x(p.hours).toFixed(1)},${y(p.free_share).toFixed(1)}`)
    .join("");
  const sortedDesc = known.slice().sort((a, b) => b.hours - a.hours);
  const area = sortedDesc.length
    ? `${path}L${x(sortedDesc.at(-1)!.hours).toFixed(1)},${y(0)}L${x(sortedDesc[0].hours).toFixed(1)},${y(0)}Z`
    : "";

  // Shaded band down to the pessimistic bound the advice is based on.
  const lows = sortedDesc.filter((p) => p.free_low !== null);
  const band = lows.length
    ? lows.map((p, i) => `${i ? "L" : "M"}${x(p.hours).toFixed(1)},${y(p.free_share).toFixed(1)}`).join("") +
      lows
        .slice()
        .reverse()
        .map((p) => `L${x(p.hours).toFixed(1)},${y(p.free_low!).toFixed(1)}`)
        .join("") +
      "Z"
    : "";

  const dayTicks = Array.from({ length: Math.floor(maxH / 24) + 1 }, (_, i) => i * 24);
  const active = hover === null ? null : known.find((p) => p.hours === hover) ?? null;
  const marker = bookBy !== null && bookBy >= 0 ? known.find((p) => p.hours === bookBy) : undefined;

  function onMove(e: React.PointerEvent<SVGSVGElement>) {
    const r = ref.current?.getBoundingClientRect();
    if (!r || !known.length) return;
    const px = ((e.clientX - r.left) / r.width) * W;
    let best = known[0];
    for (const p of known) if (Math.abs(x(p.hours) - px) < Math.abs(x(best.hours) - px)) best = p;
    setHover(best.hours);
  }

  const summary = known.length
    ? `Share of slots still free by lead time: ${known
        .filter((p) => p.hours % 24 === 0)
        .map((p) => `${leadLabel(p.hours)} ${pct(p.free_share)}`)
        .join(", ")}`
    : "Not enough data";

  return (
    <div className="relative">
      <svg
        ref={ref}
        viewBox={`0 0 ${W} ${H}`}
        className="w-full touch-none select-none"
        role="img"
        aria-label={summary}
        onPointerMove={onMove}
        onPointerLeave={() => setHover(null)}
      >
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <line x1={pad.l} x2={W - pad.r} y1={y(v)} y2={y(v)} stroke={GRID} strokeWidth={1} />
            <text x={pad.l - 8} y={y(v) + 4} textAnchor="end" fontSize={12.5} fill={INK_3} className="tabular">
              {v * 100}%
            </text>
          </g>
        ))}
        {dayTicks.map((h) => (
          <text key={h} x={x(h)} y={H - 8} textAnchor="middle" fontSize={12.5} fill={INK_3}>
            {h === 0 ? "Start" : `${h / 24}d`}
          </text>
        ))}
        <path d={area} fill={LINE} opacity={0.07} />
        <path d={band} fill={LINE} opacity={0.16} />
        <path d={path} fill="none" stroke={LINE} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {marker && (
          <g>
            <line x1={x(marker.hours)} x2={x(marker.hours)} y1={y(marker.free_share)} y2={y(0)} stroke={LINE} strokeWidth={1} opacity={0.5} />
            <circle cx={x(marker.hours)} cy={y(marker.free_share)} r={5} fill={LINE} stroke={RING} strokeWidth={2} />
            <text
              x={x(marker.hours)}
              y={y(marker.free_share) - 12}
              textAnchor={x(marker.hours) > W - 60 ? "end" : x(marker.hours) < pad.l + 40 ? "start" : "middle"}
              fontSize={12.5}
              fontWeight={600}
              fill="var(--color-ink)"
            >
              Book by here
            </text>
          </g>
        )}
        {active && (
          <g pointerEvents="none">
            <line x1={x(active.hours)} x2={x(active.hours)} y1={pad.t} y2={y(0)} stroke={INK_3} strokeWidth={1} />
            <circle cx={x(active.hours)} cy={y(active.free_share)} r={4.5} fill={LINE} stroke={RING} strokeWidth={2} />
          </g>
        )}
      </svg>
      {active && (
        <div
          className="pointer-events-none absolute top-2 rounded-xl bg-inverse px-3 py-2 text-xs text-on-inverse shadow-lift"
          style={{
            left: `${(x(active.hours) / W) * 100}%`,
            transform: `translateX(${x(active.hours) > W * 0.7 ? "-105%" : "8px"})`,
          }}
        >
          <div className="text-sm font-semibold">{pct(active.free_share)} still free</div>
          {active.free_low !== null && <div className="text-on-inverse/80">at least {pct(active.free_low)} on a bad day</div>}
          <div className="text-on-inverse/70">
            {leadLabel(active.hours)} · {active.sample.toLocaleString("en-GB")} slots
          </div>
        </div>
      )}
    </div>
  );
}

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Share of slots booked by the time they start, per weekday × hour. */
export function BusyHeatmap({ cells }: { cells: HeatCell[] }) {
  const [hover, setHover] = useState<HeatCell | null>(null);
  const { hours, byKey } = useMemo(() => {
    const hs = cells.map((c) => c.hour);
    const lo = Math.min(...hs, 8);
    const hi = Math.max(...hs, 21);
    return {
      hours: Array.from({ length: hi - lo + 1 }, (_, i) => lo + i),
      byKey: new Map(cells.map((c) => [`${c.weekday}-${c.hour}`, c])),
    };
  }, [cells]);

  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto">
        <div className="relative inline-grid min-w-full gap-[3px]" style={{ gridTemplateColumns: `2.5rem repeat(${hours.length}, minmax(18px, 1fr))` }}>
          <span />
          {hours.map((h) => (
            <span key={h} className="text-center text-[10px] text-ink-3 tabular">
              {h % 3 === 0 ? String(h).padStart(2, "0") : ""}
            </span>
          ))}
          {WEEKDAYS.map((wd, w) => (
            <Row key={wd} label={wd}>
              {hours.map((h) => {
                const c = byKey.get(`${w}-${h}`);
                if (!c) return <span key={h} className="h-6 rounded-[4px]" />;
                const known = c.booked_share !== null;
                return (
                  <button
                    key={h}
                    type="button"
                    aria-label={`${wd} ${String(h).padStart(2, "0")}:00, ${known ? `${pct(c.booked_share)} booked` : "not enough data"}, ${c.slots} slots`}
                    onPointerEnter={() => setHover(c)}
                    onPointerLeave={() => setHover(null)}
                    onFocus={() => setHover(c)}
                    onBlur={() => setHover(null)}
                    className={`h-6 rounded-[4px] transition hover:scale-110 hover:shadow-[0_0_0_2px_var(--color-surface),0_0_0_3px_var(--color-ink)] focus-visible:scale-110 ${known ? "" : "border border-dashed border-line-strong"}`}
                    style={known ? { background: rampColor(c.booked_share!) } : undefined}
                  />
                );
              })}
            </Row>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3 text-xs text-ink-3">
        <div className="flex items-center gap-2">
          <span>Mostly free</span>
          <span className="flex overflow-hidden rounded-full">
            {RAMP.map((c) => (
              <span key={c} className="h-2.5 w-5" style={{ background: c }} />
            ))}
          </span>
          <span>Fully booked</span>
        </div>
        <span className="min-h-4 text-ink-2" aria-live="polite">
          {hover &&
            `${WEEKDAYS[hover.weekday]} ${String(hover.hour).padStart(2, "0")}:00 · ${
              hover.booked_share === null ? "not enough data yet" : `${pct(hover.booked_share)} booked`
            } · ${hover.slots} slots`}
        </span>
      </div>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <>
      <span className="self-center text-xs font-medium text-ink-2">{label}</span>
      {children}
    </>
  );
}

/** The table view: every value reachable without hover or colour. */
export function CurveTable({ points }: { points: CurvePoint[] }) {
  const rows = points.filter((p) => p.hours % 24 === 0 || p.hours < 24 && p.hours % 6 === 0);
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-xs text-ink-3">
        <tr>
          <th className="py-1.5 font-medium">Before start</th>
          <th className="py-1.5 text-right font-medium">Still free</th>
          <th className="py-1.5 text-right font-medium">Bad day</th>
          <th className="py-1.5 text-right font-medium">Slots watched</th>
        </tr>
      </thead>
      <tbody className="tabular">
        {rows.map((p) => (
          <tr key={p.hours} className="border-t border-line">
            <td className="py-1.5">{leadLabel(p.hours)}</td>
            <td className="py-1.5 text-right">{p.free_share === null ? "–" : pct(p.free_share)}</td>
            <td className="py-1.5 text-right">{p.free_low === null ? "–" : pct(p.free_low)}</td>
            <td className="py-1.5 text-right text-ink-3">{p.sample.toLocaleString("en-GB")}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function HeatTable({ cells }: { cells: HeatCell[] }) {
  const rows = cells.filter((c) => c.booked_share !== null);
  return (
    <div className="max-h-72 overflow-y-auto">
      <table className="w-full text-sm">
        <thead className="sticky top-0 bg-surface text-left text-xs text-ink-3">
          <tr>
            <th className="py-1.5 font-medium">When</th>
            <th className="py-1.5 text-right font-medium">Booked</th>
            <th className="py-1.5 text-right font-medium">Slots</th>
          </tr>
        </thead>
        <tbody className="tabular">
          {rows.map((c) => (
            <tr key={`${c.weekday}-${c.hour}`} className="border-t border-line">
              <td className="py-1.5">
                {WEEKDAYS[c.weekday]} {String(c.hour).padStart(2, "0")}:00
              </td>
              <td className="py-1.5 text-right">{pct(c.booked_share)}</td>
              <td className="py-1.5 text-right text-ink-3">{c.slots}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/**
 * Calibration: for forecasts that said "x% chance it's still free", how often
 * it really was. Dots on the diagonal mean the forecasts can be taken at face value.
 */
export function CalibrationChart({ bins }: { bins: Accuracy["calibration"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const S = 220;
  const pad = 36; // left and bottom, for the axis labels
  const gap = 18; // top and right, so the 100% labels fit
  const pos = (v: number) => pad + v * (S - pad - gap);
  const yPos = (v: number) => S - pad - v * (S - pad - gap);
  const active = hover === null ? null : bins[hover];
  const summary = bins.map((b) => `Forecast ${pct(b.predicted)}, actually ${pct(b.observed)}`).join("; ");
  return (
    <div className="relative mx-auto w-full max-w-64 self-center">
      <svg viewBox={`0 0 ${S} ${S}`} className="w-full" role="img" aria-label={`Calibration: ${summary}`}>
        {[0, 0.5, 1].map((v) => (
          <g key={v}>
            <line x1={pos(0)} x2={pos(1)} y1={yPos(v)} y2={yPos(v)} stroke={GRID} />
            <text x={pos(0) - 6} y={yPos(v) + 4} textAnchor="end" fontSize={11} fill={INK_3}>
              {v * 100}%
            </text>
            <text x={pos(v)} y={S - pad + 16} textAnchor="middle" fontSize={11} fill={INK_3}>
              {v * 100}%
            </text>
          </g>
        ))}
        <line x1={pos(0)} y1={yPos(0)} x2={pos(1)} y2={yPos(1)} stroke={INK_3} strokeDasharray="3 4" />
        {bins.map((b, i) => (
          <g key={b.lo} onPointerEnter={() => setHover(i)} onPointerLeave={() => setHover(null)}>
            <circle cx={pos(b.predicted)} cy={yPos(b.observed)} r={12} fill="transparent" />
            <circle cx={pos(b.predicted)} cy={yPos(b.observed)} r={hover === i ? 6 : 4.5} fill={LINE} stroke={RING} strokeWidth={2} />
          </g>
        ))}
      </svg>
      <div className="mt-1 flex justify-between text-[11px] text-ink-3">
        <span>↑ Actually free</span>
        <span>Forecast →</span>
      </div>
      {active && (
        <div className="pointer-events-none absolute top-0 left-1/2 -translate-x-1/2 rounded-xl bg-inverse px-3 py-2 text-xs whitespace-nowrap text-on-inverse shadow-lift">
          <div className="text-sm font-semibold">Said {pct(active.predicted)}, was {pct(active.observed)}</div>
          <div className="text-on-inverse/70">{active.n.toLocaleString("en-GB")} forecasts</div>
        </div>
      )}
    </div>
  );
}
