"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { type Location, type PollInput, pollStore, send, useApi } from "@/lib/api";
import { addDays, daysBetween, isoDay, libraryName, weekdayShort } from "@/lib/format";
import { Field, Segmented, Select, Stepper, cx } from "./ui";

const DURATIONS = [60, 90, 120, 180, 240];
const HOURS = Array.from({ length: 17 }, (_, i) => i + 7); // 07:00 – 23:00
const hh = (h: number) => `${String(h).padStart(2, "0")}:00`;
const PRESET_TIMES: Record<string, [number, number]> = {
  morning: [8, 12],
  afternoon: [12, 17],
  evening: [17, 23],
};

export function PollCreate() {
  const params = useSearchParams();
  const router = useRouter();
  const today = isoDay(new Date());

  // Prefill from the Find page's search, when we came from there.
  const preset = PRESET_TIMES[params.get("time") ?? ""];
  const startDay = params.get("day") && params.get("day")! >= today ? params.get("day")! : today;
  const [title, setTitle] = useState("");
  const [people, setPeople] = useState(Number(params.get("people")) || 4);
  const [minutes, setMinutes] = useState(DURATIONS.includes(Number(params.get("minutes"))) ? Number(params.get("minutes")) : 120);
  const [from, setFrom] = useState(startDay);
  const [to, setTo] = useState(params.get("day") ? startDay : addDays(today, 4));
  const [earliest, setEarliest] = useState(preset?.[0] ?? 9);
  const [latest, setLatest] = useState(preset?.[1] ?? 19);
  const [library, setLibrary] = useState(Number(params.get("library")) || 0);
  const [picking, setPicking] = useState(false); // waiting for the range's second click
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { data: locations } = useApi<Location[]>("/locations");
  const days = daysBetween(today, addDays(today, 13));

  function pickDay(d: string) {
    if (!picking || d < from) {
      setFrom(d);
      setTo(d);
      setPicking(true);
    } else {
      setTo(d);
      setPicking(false);
    }
  }

  const windowTooShort = (latest - earliest) * 60 < minutes;

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const body: PollInput = {
        title: title.trim() || "Group meeting",
        people,
        minutes,
        date_from: from,
        date_to: to,
        earliest: hh(earliest),
        latest: latest === 24 ? "24:00" : hh(latest),
        location_ids: library ? [library] : [],
      };
      const { id, admin_token } = await send<{ id: string; admin_token: string }>("POST", "/polls", body);
      pollStore.setAdmin(id, admin_token);
      router.push(`/poll/${id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't create the poll");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={create} className="card flex flex-col gap-7 p-5 sm:p-7">
      <Field label="What's it for">
        <input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={80}
          aria-label="What's it for"
          placeholder="Group meeting"
          className="w-full max-w-md rounded-2xl bg-sunken px-4 py-2.5 text-base outline-none placeholder:text-ink-3 focus:ring-2 focus:ring-accent/40"
        />
      </Field>

      <div className="flex flex-wrap gap-x-10 gap-y-6">
        <Field label="Group size">
          <Stepper value={people} onChange={setPeople} min={1} max={20} label="people" unit={(n) => (n === 1 ? "person" : "people")} />
        </Field>
        <Field label="How long">
          <Segmented
            label="Meeting length"
            value={minutes}
            onChange={setMinutes}
            options={DURATIONS.map((m) => ({ value: m, label: m % 60 ? `${Math.floor(m / 60)}½ h` : `${m / 60} h` }))}
          />
        </Field>
      </div>

      <Field label={picking ? "Now pick the last day" : "Which days"}>
        <div className="grid grid-cols-7 gap-1.5" role="group" aria-label="Days to poll">
          {days.map((d) => {
            const inRange = d >= from && d <= to;
            const edge = d === from || d === to;
            return (
              <button
                key={d}
                type="button"
                onClick={() => pickDay(d)}
                aria-pressed={inRange}
                className={cx(
                  "flex flex-col items-center rounded-2xl px-2 py-2 text-sm transition sm:px-3",
                  edge ? "bg-brand text-white shadow-[0_6px_14px_-8px_rgb(236_63_85/0.8)]" : inRange ? "bg-accent-soft text-accent-deep" : "bg-sunken text-ink-2 hover:text-ink",
                )}
              >
                <span className="text-[11px] font-medium opacity-80">{weekdayShort(d)}</span>
                <span className="font-semibold tabular">{Number(d.slice(8))}</span>
              </button>
            );
          })}
        </div>
      </Field>

      <div className="flex flex-wrap gap-x-10 gap-y-6">
        <Field label="Between">
          <div className="flex items-center gap-2">
            <Select label="Earliest" value={earliest} onChange={setEarliest} options={HOURS.slice(0, -1).map((h) => ({ value: h, label: hh(h) }))} />
            <span className="text-ink-3">and</span>
            <Select label="Latest" value={latest} onChange={setLatest} options={HOURS.filter((h) => h > earliest).concat(24).map((h) => ({ value: h, label: h === 24 ? "midnight" : hh(h) }))} />
          </div>
        </Field>
        <Field label="Library">
          <Select
            label="Library"
            value={library}
            onChange={setLibrary}
            options={[{ value: 0, label: "Any library" }, ...(locations ?? []).filter((l) => l.rooms > 0).map((l) => ({ value: l.id, label: libraryName(l.name) }))]}
          />
        </Field>
      </div>

      <div className="flex flex-wrap items-center gap-4 border-t border-line pt-6">
        <button
          type="submit"
          disabled={busy || windowTooShort}
          className="rounded-full bg-brand px-6 py-3 font-semibold text-white shadow-[0_8px_20px_-8px_rgb(236_63_85/0.7)] transition hover:brightness-105 active:scale-[0.98] disabled:opacity-50"
        >
          {busy ? "Creating…" : "Create poll"}
        </button>
        <p className="text-sm text-ink-3">
          {windowTooShort ? "The time window is shorter than the meeting." : error ? <span className="text-accent-deep">{error}</span> : "You'll get a link to send to your group. No sign-up for anyone."}
        </p>
      </div>
    </form>
  );
}
