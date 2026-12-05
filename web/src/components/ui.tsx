"use client";

import type { ReactNode } from "react";

export function cx(...parts: (string | false | null | undefined)[]) {
  return parts.filter(Boolean).join(" ");
}

/** Pill-shaped segmented control (one choice). */
export function Segmented<T extends string | number>({
  options,
  value,
  onChange,
  label,
  size = "md",
}: {
  options: { value: T; label: ReactNode; hint?: string }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "md";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-1 rounded-full bg-sunken p-1">
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={String(o.value)}
            role="radio"
            aria-checked={on}
            title={o.hint}
            onClick={() => onChange(o.value)}
            className={cx(
              "rounded-full font-medium whitespace-nowrap transition-all",
              size === "sm" ? "px-3 py-1 text-[13px]" : "px-4 py-1.5 text-sm",
              on ? "bg-surface text-accent-deep shadow-[0_1px_3px_rgb(var(--shadow-tint)/0.12)]" : "text-ink-2 hover:text-ink",
            )}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Stepper({
  value,
  onChange,
  min,
  max,
  label,
  unit,
}: {
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  label: string;
  unit: (n: number) => string;
}) {
  const btn =
    "grid size-8 place-items-center rounded-full bg-surface text-lg leading-none text-ink-2 shadow-[0_1px_3px_rgb(var(--shadow-tint)/0.12)] transition hover:text-accent-deep disabled:opacity-35 disabled:hover:text-ink-2";
  return (
    <div className="inline-flex items-center gap-1 rounded-full bg-sunken p-1" role="group" aria-label={label}>
      <button className={btn} onClick={() => onChange(Math.max(min, value - 1))} disabled={value <= min} aria-label={`Fewer ${label}`}>
        −
      </button>
      <span className="min-w-[5.5rem] text-center text-sm font-semibold tabular" aria-live="polite">
        {value} {unit(value)}
      </span>
      <button className={btn} onClick={() => onChange(Math.min(max, value + 1))} disabled={value >= max} aria-label={`More ${label}`}>
        +
      </button>
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-col items-start gap-2">
      <span className="text-[11px] font-semibold tracking-[0.08em] text-ink-3 uppercase">{label}</span>
      {children}
    </div>
  );
}

export function Select<T extends string | number>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div className="relative">
      <select
        aria-label={label}
        value={String(value)}
        onChange={(e) => {
          const raw = e.target.value;
          const match = options.find((o) => String(o.value) === raw);
          if (match) onChange(match.value);
        }}
        className="appearance-none rounded-full bg-sunken py-2 pr-9 pl-4 text-sm font-medium text-ink outline-none hover:bg-select-hover"
      >
        {options.map((o) => (
          <option key={String(o.value)} value={String(o.value)}>
            {o.label}
          </option>
        ))}
      </select>
      <svg className="pointer-events-none absolute top-1/2 right-3.5 size-3.5 -translate-y-1/2 text-ink-3" viewBox="0 0 16 16" fill="none">
        <path d="M4 6l4 4 4-4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </div>
  );
}

export function BookButton({ href, compact = false }: { href: string; compact?: boolean }) {
  return (
    <a
      href={href}
      title="Opens this room on UCL's booking site, on the right day"
      target="_blank"
      rel="noopener noreferrer"
      className={cx(
        "group inline-flex shrink-0 items-center gap-1.5 rounded-full bg-brand whitespace-nowrap font-semibold text-white shadow-[0_6px_16px_-6px_rgb(236_63_85/0.6)] transition hover:brightness-105 active:scale-[0.98]",
        compact ? "px-3.5 py-1.5 text-[13px]" : "px-4 py-2 text-sm",
      )}
    >
      {compact ? "Book" : "Book on UCL"}
      <svg className="size-3.5 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5" viewBox="0 0 16 16" fill="none">
        <path d="M5 11l6-6M6 5h5v5" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
    </a>
  );
}

export function Pill({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "sun" | "accent" }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap",
        tone === "neutral" && "bg-sunken text-ink-2",
        tone === "sun" && "bg-sun text-sun-ink",
        tone === "accent" && "bg-accent-soft text-accent-deep",
      )}
    >
      {children}
    </span>
  );
}

export function PeopleIcon({ className = "size-3.5" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 16 16" fill="none" aria-hidden>
      <circle cx="6" cy="5.5" r="2.25" stroke="currentColor" strokeWidth="1.5" />
      <path d="M2 13c.4-2.2 2-3.5 4-3.5s3.6 1.3 4 3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      <path d="M10.5 3.6a2.2 2.2 0 010 3.9M12 9.8c1.1.5 1.8 1.6 2 3.2" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
    </svg>
  );
}

export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="card flex flex-col items-center gap-3 px-6 py-14 text-center">
      <div className="grid size-12 place-items-center rounded-2xl bg-accent-tint text-accent">
        <svg className="size-6" viewBox="0 0 24 24" fill="none" aria-hidden>
          <rect x="4" y="5" width="16" height="15" rx="3" stroke="currentColor" strokeWidth="1.8" />
          <path d="M4 10h16M9 3v4M15 3v4" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
        </svg>
      </div>
      <h3 className="text-lg font-semibold">{title}</h3>
      {children && <div className="max-w-md text-sm text-ink-2">{children}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: Error & { status?: number } }) {
  const tooMany = error.status === 429;
  return (
    <div role="alert" className="card border border-alert-line bg-accent-tint px-5 py-4 text-sm text-accent-deep">
      {tooMany ? (
        "You're going a bit fast. Wait a minute, then try again."
      ) : (
        <>
          Couldn&apos;t load this just now. Check your connection and try again in a moment.
          {process.env.NODE_ENV === "development" && (
            <>
              {" "}
              ({error.message}. Is <code className="font-mono">findaroom serve</code> running?)
            </>
          )}
        </>
      )}
    </div>
  );
}
