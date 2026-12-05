"use client";

import { type Feature, useApi } from "@/lib/api";
import { cx } from "./ui";

/** Parse "780,302" from the URL. */
export function parseFeatures(value: string | null): number[] {
  return (value ?? "")
    .split(",")
    .map(Number)
    .filter((n) => Number.isInteger(n) && n > 0);
}

/** Toggle chips for room features (whiteboard, screen, ...). Selecting several means "all of them". */
export function FeatureFilter({
  kind,
  value,
  onChange,
}: {
  kind: "room" | "seat";
  value: number[];
  onChange: (ids: number[]) => void;
}) {
  const { data } = useApi<Feature[]>("/features");
  const options = (data ?? []).filter((f) => (kind === "room" ? f.rooms : f.seats) > 0 || value.includes(f.id));
  if (!options.length) return null;
  return (
    <div role="group" aria-label="Room features" className="flex flex-wrap gap-1.5">
      {options.map((f) => {
        const on = value.includes(f.id);
        return (
          <button
            key={f.id}
            type="button"
            aria-pressed={on}
            title={f.name}
            onClick={() => onChange(on ? value.filter((v) => v !== f.id) : [...value, f.id])}
            className={cx(
              "rounded-full px-3 py-1.5 text-sm font-medium transition",
              on ? "bg-inverse text-on-inverse" : "bg-sunken text-ink-2 hover:text-ink",
            )}
          >
            {on && <span aria-hidden>✓ </span>}
            {f.label}
          </button>
        );
      })}
    </div>
  );
}
