"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { type Poll, send } from "@/lib/api";
import { Field, Segmented, Select, Stepper } from "./ui";

const DURATIONS = [60, 90, 120, 180, 240];
const HOURS = Array.from({ length: 17 }, (_, i) => i + 7); // 07:00 – 23:00
const hh = (h: number) => `${String(h).padStart(2, "0")}:00`;
const hour = (t: string) => (t === "24:00" ? 24 : Number(t.slice(0, 2)));

/** The creator's controls: change the settings, close the poll, or delete it. */
export function ManagePoll({ poll, admin, onChanged }: { poll: Poll; admin: string; onChanged: () => void }) {
  const router = useRouter();
  const [title, setTitle] = useState(poll.title);
  const [people, setPeople] = useState(poll.people);
  const [minutes, setMinutes] = useState(poll.minutes);
  const [from, setFrom] = useState(poll.date_from);
  const [to, setTo] = useState(poll.date_to);
  const [earliest, setEarliest] = useState(hour(poll.earliest));
  const [latest, setLatest] = useState(hour(poll.latest));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const head = { "X-Admin-Token": admin };

  async function run(action: () => Promise<void>, done: string) {
    setBusy(true);
    setNote(null);
    try {
      await action();
      setNote({ ok: true, text: done });
      onChanged();
    } catch (e) {
      setNote({ ok: false, text: e instanceof Error ? e.message : "That didn't work" });
    } finally {
      setBusy(false);
    }
  }

  const save = (e: React.FormEvent) => {
    e.preventDefault();
    const body = {
      title: title.trim() || poll.title,
      people,
      minutes,
      date_from: from,
      date_to: to < from ? from : to,
      earliest: hh(earliest),
      latest: latest === 24 ? "24:00" : hh(latest),
    };
    run(() => send("PATCH", `/polls/${poll.id}`, body, head), "Saved. Answers outside the new days or hours are hidden, not deleted.");
  };

  const toggleClosed = () =>
    run(
      () => send("PATCH", `/polls/${poll.id}`, { closed: !poll.closed }, head),
      poll.closed ? "Reopened: people can answer again." : "Closed: nobody can add or change answers.",
    );

  async function remove() {
    if (!confirm(`Delete "${poll.title}" and everyone's answers? This can't be undone.`)) return;
    setBusy(true);
    try {
      await send("DELETE", `/polls/${poll.id}`, undefined, head);
      router.push("/poll/new");
    } catch (e) {
      setNote({ ok: false, text: e instanceof Error ? e.message : "Couldn't delete the poll" });
      setBusy(false);
    }
  }

  const input = "rounded-2xl bg-sunken px-4 py-2.5 outline-none focus:ring-2 focus:ring-accent/40";
  return (
    <details className="card group p-5 [&_summary::-webkit-details-marker]:hidden">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 font-semibold">
        Manage poll
        <span aria-hidden className="text-ink-3 transition group-open:rotate-180">
          ▾
        </span>
      </summary>
      <p className="mt-1 text-xs text-ink-3">Only you see this, because you created the poll in this browser.</p>

      <form onSubmit={save} className="mt-4 flex flex-col gap-5 border-t border-line pt-4">
        <div className="self-stretch">
          <Field label="Title">
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={80} aria-label="Poll title" className={`${input} w-full self-stretch`} />
          </Field>
        </div>
        <div className="flex flex-wrap gap-x-8 gap-y-5">
          <Field label="Group size">
            <Stepper value={people} onChange={setPeople} min={1} max={20} label="people" unit={(n) => (n === 1 ? "person" : "people")} />
          </Field>
          <Field label="How long">
            <Segmented
              size="sm"
              label="Meeting length"
              value={minutes}
              onChange={setMinutes}
              options={DURATIONS.map((m) => ({ value: m, label: m % 60 ? `${Math.floor(m / 60)}½ h` : `${m / 60} h` }))}
            />
          </Field>
        </div>
        <div className="flex flex-wrap gap-x-8 gap-y-5">
          <Field label="From">
            <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="First day" className={input} required />
          </Field>
          <Field label="To">
            <input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} aria-label="Last day" className={input} required />
          </Field>
        </div>
        <Field label="Between">
          <div className="flex items-center gap-2">
            <Select label="Earliest" value={earliest} onChange={setEarliest} options={HOURS.slice(0, -1).map((h) => ({ value: h, label: hh(h) }))} />
            <span className="text-ink-3">and</span>
            <Select
              label="Latest"
              value={latest}
              onChange={setLatest}
              options={HOURS.filter((h) => h > earliest)
                .concat(24)
                .map((h) => ({ value: h, label: h === 24 ? "midnight" : hh(h) }))}
            />
          </div>
        </Field>
        <div>
          <button type="submit" disabled={busy} className="rounded-full bg-inverse px-5 py-2.5 text-sm font-semibold text-on-inverse hover:opacity-90 disabled:opacity-50">
            Save changes
          </button>
        </div>
      </form>

      <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
        <button onClick={toggleClosed} disabled={busy} className="rounded-full bg-sunken px-4 py-2 text-sm font-semibold text-ink-2 hover:text-ink disabled:opacity-50">
          {poll.closed ? "Reopen poll" : "Close poll"}
        </button>
        <button onClick={remove} disabled={busy} className="rounded-full px-4 py-2 text-sm font-semibold text-accent-deep hover:bg-accent-tint disabled:opacity-50">
          Delete poll
        </button>
      </div>
      {note && (
        <p role="status" className={note.ok ? "mt-3 text-sm text-ink-2" : "mt-3 text-sm text-accent-deep"}>
          {note.text}
        </p>
      )}
    </details>
  );
}
