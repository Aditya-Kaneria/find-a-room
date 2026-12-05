"use client";

import { useEffect, useRef, useState } from "react";
import type { PollAnswer } from "@/lib/api";
import { weekdayShort } from "@/lib/format";
import { RAMP } from "./charts";
import { cx } from "./ui";

interface Common {
  days: string[];
  times: string[]; // "HH:MM" slot starts
  roomsFree: Record<string, number>;
}

function Frame({ days, times, children }: Common & { children: (key: string) => React.ReactNode }) {
  return (
    <div className="overflow-x-auto pb-1">
      <div
        className="grid min-w-fit gap-x-[3px] gap-y-[2px]"
        style={{ gridTemplateColumns: `2.75rem repeat(${days.length}, minmax(40px, 1fr))` }}
      >
        <span />
        {days.map((d) => (
          <div key={d} className="pb-1.5 text-center leading-tight">
            <div className="text-[11px] text-ink-3">{weekdayShort(d)}</div>
            <div className="text-sm font-semibold tabular">{Number(d.slice(8))}</div>
          </div>
        ))}
        {times.map((t) => (
          <Row key={t} time={t}>
            {days.map((d) => children(`${d}T${t}`))}
          </Row>
        ))}
      </div>
    </div>
  );
}

function Row({ time, children }: { time: string; children: React.ReactNode }) {
  const onHour = time.endsWith(":00");
  return (
    <>
      <span className={cx("-mt-1.5 pr-2 text-right text-[11px] text-ink-3 tabular", !onHour && "invisible")}>{time}</span>
      {children}
    </>
  );
}

/**
 * One tab stop for a whole grid of cells; arrow keys move between them
 * (a "roving tabindex"), so keyboard users don't tab through hundreds of slots.
 */
function useRovingGrid({ days, times }: Common) {
  const [focusKey, setFocusKey] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const tabKey = focusKey ?? `${days[0]}T${times[0]}`;
  function arrow(e: React.KeyboardEvent, key: string): boolean {
    const step = ({ ArrowUp: [0, -1], ArrowDown: [0, 1], ArrowLeft: [-1, 0], ArrowRight: [1, 0] } as Record<string, number[]>)[e.key];
    if (!step) return false;
    e.preventDefault();
    const di = days.indexOf(key.slice(0, 10)) + step[0];
    const ti = times.indexOf(key.slice(11)) + step[1];
    if (di >= 0 && ti >= 0 && di < days.length && ti < times.length) {
      const next = `${days[di]}T${times[ti]}`;
      setFocusKey(next);
      root.current?.querySelector<HTMLElement>(`[data-key="${next}"]`)?.focus();
    }
    return true;
  }
  return { root, tabKey, setFocusKey, arrow };
}

/**
 * Your availability: press and drag to paint a rectangle. Starting on an empty
 * cell adds, starting on a selected one removes, like When2Meet. Selecting the
 * whole rectangle from the anchor (rather than each cell the pointer crosses)
 * means a fast drag can't skip cells.
 */
export function PaintGrid({ selected, onChange, ...common }: Common & { selected: Set<string>; onChange: (s: Set<string>) => void }) {
  // The ref drives event handling; the state mirrors it for rendering.
  const drag = useRef<{ adding: boolean; base: Set<string>; anchor: string; set: Set<string> } | null>(null);
  const [dragSet, setDragSet] = useState<Set<string> | null>(null);
  const { root, tabKey, setFocusKey, arrow } = useRovingGrid(common);

  useEffect(() => {
    const end = () => {
      if (drag.current) {
        onChange(drag.current.set);
        drag.current = null;
        setDragSet(null);
      }
    };
    window.addEventListener("pointerup", end);
    window.addEventListener("pointercancel", end);
    return () => {
      window.removeEventListener("pointerup", end);
      window.removeEventListener("pointercancel", end);
    };
  }, [onChange]);

  const current = dragSet ?? selected;

  function paintTo(key: string | undefined) {
    const d = drag.current;
    if (!key || !d) return;
    const [d0, t0] = [common.days.indexOf(d.anchor.slice(0, 10)), common.times.indexOf(d.anchor.slice(11))];
    const [d1, t1] = [common.days.indexOf(key.slice(0, 10)), common.times.indexOf(key.slice(11))];
    if (d1 < 0 || t1 < 0) return;
    const next = new Set(d.base);
    for (let i = Math.min(d0, d1); i <= Math.max(d0, d1); i++)
      for (let j = Math.min(t0, t1); j <= Math.max(t0, t1); j++) {
        const k = `${common.days[i]}T${common.times[j]}`;
        if (d.adding) next.add(k);
        else next.delete(k);
      }
    d.set = next;
    setDragSet(next);
  }

  return (
    <div
      ref={root}
      className="touch-none select-none"
      role="group"
      aria-label="Your free times. Arrow keys move, Space or Enter marks a slot."
      onPointerMove={(e) => {
        if (!drag.current) return;
        const el = document.elementFromPoint(e.clientX, e.clientY) as HTMLElement | null;
        paintTo(el?.dataset.key);
      }}
    >
      <Frame {...common}>
        {(key) => {
          const on = current.has(key);
          const noRoom = common.roomsFree[key] === 0;
          return (
            <button
              key={key}
              type="button"
              data-key={key}
              aria-pressed={on}
              aria-label={`${key.replace("T", " ")}${on ? ", free" : ""}${noRoom ? ", no room free" : ""}`}
              onPointerDown={(e) => {
                e.preventDefault();
                drag.current = { adding: !selected.has(key), base: selected, anchor: key, set: selected };
                paintTo(key);
              }}
              tabIndex={key === tabKey ? 0 : -1}
              onFocus={() => setFocusKey(key)}
              onKeyDown={(e) => {
                if (arrow(e, key)) return;
                if (e.key === " " || e.key === "Enter") {
                  e.preventDefault();
                  const next = new Set(selected);
                  if (on) next.delete(key);
                  else next.add(key);
                  onChange(next);
                }
              }}
              title={noRoom ? "No room that fits your group is free then" : undefined}
              className={cx(
                "h-[18px] rounded-[4px] transition-colors",
                on ? "bg-brand" : noRoom ? "hatch" : "bg-sunken hover:bg-accent-soft",
                key.endsWith(":00") && !on && "shadow-[inset_0_1px_0_var(--color-line)]",
              )}
            />
          );
        }}
      </Frame>
    </div>
  );
}

/** Everyone's availability: darker = more people free. */
export function GroupGrid({
  answers,
  highlight,
  onHover,
  ...common
}: Common & { answers: PollAnswer[]; highlight: string | null; onHover: (key: string | null) => void }) {
  const total = answers.length;
  const counts = new Map<string, number>();
  for (const a of answers) for (const k of a.available) counts.set(k, (counts.get(k) ?? 0) + 1);
  const highlighted = new Set(answers.find((a) => a.name === highlight)?.available ?? []);
  const { root, tabKey, setFocusKey, arrow } = useRovingGrid(common);

  return (
    <div ref={root} role="group" aria-label="Everyone's free times. Arrow keys move between slots." onPointerLeave={() => onHover(null)}>
      <Frame {...common}>
        {(key) => {
          const n = counts.get(key) ?? 0;
          const share = total ? n / total : 0;
          const all = total > 0 && n === total;
          return (
            <button
              key={key}
              type="button"
              data-key={key}
              aria-label={`${key.replace("T", " ")}: ${n} of ${total} free`}
              tabIndex={key === tabKey ? 0 : -1}
              onKeyDown={(e) => arrow(e, key)}
              onPointerEnter={() => onHover(key)}
              onFocus={() => {
                setFocusKey(key);
                onHover(key);
              }}
              className={cx(
                "relative h-[18px] rounded-[4px] transition",
                n === 0 && (common.roomsFree[key] === 0 ? "hatch" : "bg-sunken"),
                highlight && !highlighted.has(key) && "opacity-25",
                "hover:shadow-[0_0_0_2px_var(--color-surface),0_0_0_3px_var(--color-ink)]",
              )}
              style={n ? { background: all ? RAMP[6] : RAMP[Math.min(RAMP.length - 2, Math.max(1, Math.round(share * (RAMP.length - 2))))] } : undefined}
            >
              {all && <span className="absolute inset-0 m-auto size-1.5 rounded-full bg-white/90" aria-hidden />}
            </button>
          );
        }}
      </Frame>
    </div>
  );
}
