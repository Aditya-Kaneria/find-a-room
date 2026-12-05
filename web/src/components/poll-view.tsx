"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { type Forecast, type MyAnswer, type Poll, type PollOption, pollStore, send, useApi } from "@/lib/api";
import { dayLabel, duration, isoDay, libraryName, roomName, shortDay } from "@/lib/format";
import { RAMP } from "./charts";
import { ManagePoll } from "./poll-manage";
import { GroupGrid, PaintGrid } from "./poll-grid";
import { BookButton, EmptyState, PeopleIcon, Pill, Segmented, cx } from "./ui";

type SaveState = "idle" | "saving" | "saved" | "error";

const noop = () => () => {};

export function PollView() {
  const { id } = useParams<{ id: string }>();
  const { data: poll, error, mutate } = useApi<Poll>(`/polls/${id}`, {}, 15_000);

  const [admin, setAdmin] = useState<string | null>(null);
  const [mine, setMine] = useState<MyAnswer | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [name, setName] = useState("");
  const [tab, setTab] = useState<"mine" | "group">("mine");
  const [save, setSave] = useState<SaveState>("idle");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [hoverKey, setHoverKey] = useState<string | null>(null);
  const [highlight, setHighlight] = useState<string | null>(null);
  const loaded = useRef(false);

  // Keep the tab title in step after the creator renames the poll.
  useEffect(() => {
    if (poll?.title) document.title = `${poll.title} · Find A Room`;
  }, [poll?.title]);

  // Tokens live in localStorage, so read them after mount.
  useEffect(() => {
    setAdmin(pollStore.admin(id));
    const m = pollStore.mine(id);
    setMine(m);
    if (m) setName(m.name);
  }, [id]);

  // Once the poll arrives, load my saved times (only once, so polling doesn't clobber edits).
  useEffect(() => {
    if (!poll || loaded.current) return;
    loaded.current = true;
    const me = mine && poll.answers.find((a) => a.id === mine.id);
    if (me) {
      setSelected(new Set(me.available));
      setTab(poll.answers.length > 1 ? "group" : "mine");
    } else if (mine) {
      pollStore.setMine(id, null); // my answer was removed
      setMine(null);
    }
  }, [poll, mine, id]);

  const persist = useCallback(
    async (sel: Set<string>, nm: string) => {
      if (!mine) return;
      setSave("saving");
      try {
        await send("PUT", `/polls/${id}/responses/${mine.id}`, { name: nm, available: [...sel] }, { "X-Edit-Token": mine.token });
        setSave("saved");
        setSaveError(null);
        mutate();
      } catch (e) {
        setSave("error");
        setSaveError(e instanceof Error ? e.message : "Couldn't save");
      }
    },
    [mine, id, mutate],
  );

  // Autosave edits once you've answered.
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  function changeSelection(sel: Set<string>) {
    setSelected(sel);
    if (mine) {
      clearTimeout(timer.current);
      setSave("saving");
      timer.current = setTimeout(() => persist(sel, name), 500);
    }
  }

  async function submitFirst(e: React.FormEvent) {
    e.preventDefault();
    setSave("saving");
    try {
      const saved = await send<{ id: number; name: string; edit_token: string }>("POST", `/polls/${id}/responses`, {
        name,
        available: [...selected],
      });
      const m = { id: saved.id, token: saved.edit_token, name: saved.name };
      pollStore.setMine(id, m);
      setMine(m);
      setName(saved.name);
      setSave("saved");
      setSaveError(null);
      await mutate();
      setTab("group");
    } catch (err) {
      setSave("error");
      setSaveError(err instanceof Error ? err.message : "Couldn't save");
    }
  }

  async function removeAnswer(answerId: number) {
    const own = mine?.id === answerId;
    if (!confirm(own ? "Remove your answer from this poll?" : "Remove this person's answer?")) return;
    await send("DELETE", `/polls/${id}/responses/${answerId}`, undefined, own ? { "X-Edit-Token": mine!.token } : { "X-Admin-Token": admin ?? "" });
    if (own) {
      pollStore.setMine(id, null);
      setMine(null);
      setSelected(new Set());
      setName("");
    }
    mutate();
  }

  async function markBooked(spaceId: number | null, opt?: PollOption) {
    await send("PUT", `/polls/${id}/booking`, spaceId ? { space_id: spaceId, start: opt!.start, end: opt!.end } : { space_id: null }, { "X-Admin-Token": admin ?? "" });
    mutate();
  }

  if (error)
    return (
      <EmptyState title={error.status === 404 ? "This poll doesn't exist" : "Couldn't load the poll"}>
        {error.status === 404
          ? "Check the link you were sent. Polls are also deleted 30 days after their last day."
          : error.status === 429
            ? "You're going a bit fast. Wait a minute, then reload."
            : "Check your connection and try again in a moment."}{" "}
        <Link href="/poll/new" className="font-medium text-accent-deep hover:underline">
          Start a new poll
        </Link>
      </EmptyState>
    );
  if (!poll) return <PollSkeleton />;

  const today = isoDay(new Date());
  const common = { days: poll.days, times: poll.times, roomsFree: poll.rooms_free };

  return (
    <div className="flex flex-col gap-6">
      <Header poll={poll} />
      {poll.closed && (
        <p role="status" className="rounded-2xl bg-sun px-5 py-3 text-sm font-medium text-sun-ink">
          This poll is closed. {admin ? "Reopen it under Manage poll to take more answers." : "The organiser isn't taking new answers."}
        </p>
      )}
      {poll.booking && <BookedBanner poll={poll} isAdmin={!!admin} onUndo={() => markBooked(null)} />}

      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        {/* Grid */}
        <section className="card flex flex-col gap-4 p-5 sm:p-6" aria-label="Availability">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Segmented
              size="sm"
              label="Whose availability"
              value={tab}
              onChange={setTab}
              options={[
                { value: "mine", label: mine ? "Your times" : "Add your times" },
                { value: "group", label: `Everyone (${poll.answers.length})` },
              ]}
            />
            {tab === "mine" && mine && <SaveIndicator state={save} />}
          </div>

          {tab === "mine" ? (
            <>
              <p className="text-sm text-ink-2">
                {poll.closed
                  ? "Answers are locked while the poll is closed."
                  : mine
                    ? "Drag to change when you're free. Changes save automatically."
                    : "Press and drag over the times you're free."}
              </p>
              <PaintGrid {...common} selected={selected} onChange={poll.closed ? () => {} : changeSelection} />
              <div className="flex flex-wrap items-center gap-4 text-xs text-ink-3">
                <span className="flex items-center gap-1.5">
                  <span className="size-3 rounded-[3px] bg-brand" /> You&apos;re free
                </span>
                <span className="flex items-center gap-1.5">
                  <span className="hatch size-3 rounded-[3px]" /> No room free right now
                </span>
              </div>
              {!mine && !poll.closed && (
                <form onSubmit={submitFirst} className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
                  <input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    maxLength={40}
                    required
                    placeholder="Your name"
                    aria-label="Your name"
                    className="min-w-40 flex-1 rounded-full bg-sunken px-4 py-2.5 outline-none placeholder:text-ink-3 focus:ring-2 focus:ring-accent/40 sm:max-w-xs"
                  />
                  <button
                    type="submit"
                    disabled={!name.trim() || save === "saving"}
                    className="rounded-full bg-brand px-5 py-2.5 font-semibold text-white shadow-[0_6px_16px_-6px_rgb(236_63_85/0.6)] transition hover:brightness-105 disabled:opacity-50"
                  >
                    {save === "saving" ? "Saving…" : selected.size ? `Save my ${selected.size} slots` : "Save (none free)"}
                  </button>
                </form>
              )}
              {saveError && <p className="text-sm text-accent-deep">{saveError}</p>}
            </>
          ) : poll.answers.length === 0 ? (
            <p className="py-10 text-center text-sm text-ink-3">Nobody has answered yet. Send the link to your group.</p>
          ) : (
            <>
              <GroupGrid {...common} answers={poll.answers} highlight={highlight} onHover={setHoverKey} />
              <GroupLegend poll={poll} hoverKey={hoverKey} />
            </>
          )}
        </section>

        {/* Side: best times + who answered */}
        <div className="flex flex-col gap-6">
          <section className="flex flex-col gap-3" aria-label="Best times">
            <h2 className="text-lg font-semibold">Best times</h2>
            {poll.options.length === 0 ? (
              <div className="card px-5 py-8 text-center text-sm text-ink-3">
                {poll.answers.length ? "No time works for anyone yet." : "Best times appear as people answer."}
              </div>
            ) : (
              poll.options.map((o, i) => (
                <OptionCard
                  key={o.start}
                  option={o}
                  total={poll.answers.length}
                  today={today}
                  top={i === 0}
                  isAdmin={!!admin}
                  poll={poll}
                  bookedSpaceId={poll.booking?.start === o.start ? poll.booking.space.id : null}
                  onBook={(sid) => markBooked(sid, o)}
                />
              ))
            )}
          </section>

          {admin && <ManagePoll poll={poll} admin={admin} onChanged={() => mutate()} />}

          <section className="card flex flex-col gap-3 p-5" aria-label="Who's answered">
            <h2 className="font-semibold">
              Answered <span className="font-normal text-ink-3">· {poll.answers.length}</span>
            </h2>
            {poll.answers.length === 0 ? (
              <p className="text-sm text-ink-3">Nobody yet.</p>
            ) : (
              <ul className="flex flex-wrap gap-2">
                {poll.answers.map((a) => {
                  const own = mine?.id === a.id;
                  return (
                    <li key={a.id}>
                      <span
                        onPointerEnter={() => setHighlight(a.name)}
                        onPointerLeave={() => setHighlight(null)}
                        className={cx(
                          "inline-flex items-center gap-1.5 rounded-full py-1 pr-1.5 pl-3 text-sm",
                          own ? "bg-accent-soft text-accent-deep" : "bg-sunken text-ink-2",
                        )}
                      >
                        {a.name}
                        {own && <span className="text-xs opacity-70">(you)</span>}
                        {(own || admin) && (
                          <button onClick={() => removeAnswer(a.id)} aria-label={`Remove ${a.name}'s answer`} className="grid size-5 place-items-center rounded-full text-xs opacity-60 hover:bg-surface hover:opacity-100">
                            ✕
                          </button>
                        )}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}
            {poll.answers.length > 1 && <p className="text-xs text-ink-3">Hover a name to see their times on the Everyone view.</p>}
            <p className="border-t border-line pt-3 text-xs text-ink-3">
              This poll and everyone&apos;s answers are deleted after {shortDay(poll.expires_on)}.
            </p>
          </section>
        </div>
      </div>
    </div>
  );

  function GroupLegend({ poll, hoverKey }: { poll: Poll; hoverKey: string | null }) {
    const total = poll.answers.length;
    if (hoverKey) {
      const free = poll.answers.filter((a) => a.available.includes(hoverKey)).map((a) => a.name);
      const missing = poll.answers.filter((a) => !a.available.includes(hoverKey)).map((a) => a.name);
      const rooms = poll.rooms_free[hoverKey];
      return (
        <p className="min-h-10 text-sm text-ink-2" aria-live="polite">
          <strong className="font-semibold text-ink">
            {dayLabel(hoverKey.slice(0, 10), today)} {hoverKey.slice(11)}
          </strong>{" "}
          · {free.length} of {total} free{missing.length ? ` · not ${missing.join(", ")}` : ""}
          {rooms !== undefined ? ` · ${rooms} ${rooms === 1 ? "room" : "rooms"} free` : ""}
        </p>
      );
    }
    return (
      <div className="flex min-h-10 flex-wrap items-center gap-2 text-xs text-ink-3">
        <span>1 person</span>
        <span className="flex overflow-hidden rounded-full">
          {RAMP.slice(1, -1).map((c) => (
            <span key={c} className="h-2.5 w-5" style={{ background: c }} />
          ))}
          <span className="h-2.5 w-5" style={{ background: RAMP[6] }} />
        </span>
        <span>everyone ({total})</span>
      </div>
    );
  }
}

function Header({ poll }: { poll: Poll }) {
  const origin = useSyncExternalStore(
    noop,
    () => window.location.origin,
    () => "",
  );
  const url = origin ? `${origin}/poll/${poll.id}` : "";
  const [copied, setCopied] = useState(false);
  const canShare = typeof navigator !== "undefined" && "share" in navigator;
  const range = poll.date_from === poll.date_to ? shortDay(poll.date_from) : `${shortDay(poll.date_from)} – ${shortDay(poll.date_to)}`;

  const [copiedMsg, setCopiedMsg] = useState(false);
  const message = `When are you free for "${poll.title}" (${range})? Mark your times here, it takes 20 seconds and there's no sign-up: ${url}`;

  async function copy() {
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  async function copyMessage() {
    await navigator.clipboard.writeText(message);
    setCopiedMsg(true);
    setTimeout(() => setCopiedMsg(false), 1800);
  }

  return (
    <section className="card relative overflow-hidden p-5 sm:p-7">
      <div aria-hidden className="absolute -top-24 -right-20 size-72 rounded-full bg-brand opacity-[0.07] blur-2xl" />
      <p className="text-[11px] font-semibold tracking-[0.08em] text-ink-3 uppercase">Group poll</p>
      <h1 className="mt-1 text-3xl font-bold tracking-tight sm:text-4xl">{poll.title}</h1>
      <div className="mt-3 flex flex-wrap gap-2">
        <Pill>
          <PeopleIcon /> {poll.people} people
        </Pill>
        <Pill>{duration(poll.minutes)}</Pill>
        <Pill>{range}</Pill>
        <Pill>
          {poll.earliest}–{poll.latest === "24:00" ? "midnight" : poll.latest}
        </Pill>
      </div>
      <div className="mt-5 flex flex-wrap items-center gap-2">
        <input
          readOnly
          value={url}
          onFocus={(e) => e.currentTarget.select()}
          aria-label="Poll link"
          className="w-full min-w-0 rounded-full bg-sunken px-4 py-2.5 text-sm text-ink-2 outline-none sm:w-auto sm:max-w-md sm:flex-1"
        />
        <button onClick={copy} className="rounded-full bg-inverse px-4 py-2.5 text-sm font-semibold text-on-inverse transition hover:opacity-90">
          {copied ? "Copied ✓" : "Copy link"}
        </button>
        <button onClick={copyMessage} className="rounded-full bg-sunken px-4 py-2.5 text-sm font-semibold text-ink-2 hover:text-ink" title={message}>
          {copiedMsg ? "Copied ✓" : "Copy message"}
        </button>
        <a
          href={`https://wa.me/?text=${encodeURIComponent(message)}`}
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1.5 rounded-full bg-whatsapp px-4 py-2.5 text-sm font-semibold text-whatsapp-ink hover:brightness-95"
        >
          <WhatsAppIcon /> WhatsApp
        </a>
        {canShare && (
          <button
            onClick={() => navigator.share({ title: poll.title, text: message.replace(`: ${url}`, ""), url }).catch(() => {})}
            className="rounded-full bg-sunken px-4 py-2.5 text-sm font-semibold text-ink-2 hover:text-ink"
          >
            Share…
          </button>
        )}
      </div>
    </section>
  );
}

function OptionCard({
  option: o,
  total,
  today,
  top,
  isAdmin,
  poll,
  bookedSpaceId,
  onBook,
}: {
  option: PollOption;
  total: number;
  today: string;
  top: boolean;
  isAdmin: boolean;
  poll: Poll;
  bookedSpaceId: number | null;
  onBook: (spaceId: number) => void;
}) {
  const everyone = o.missing.length === 0;
  return (
    <article className={cx("card rise flex flex-col gap-3 p-4", top && "ring-2 ring-accent/60")}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-sm text-ink-3">{dayLabel(o.start.slice(0, 10), today)}</p>
          <p className="text-xl font-semibold tracking-tight tabular">
            {o.start.slice(11)}
            <span className="mx-1 font-normal text-ink-3">–</span>
            {o.end.slice(11)}
          </p>
        </div>
        {everyone ? <Pill tone="sun">Everyone free</Pill> : <Pill>{o.free.length} of {total} free</Pill>}
      </div>
      {!everyone && <p className="-mt-1 text-sm text-ink-2">Not {o.missing.join(", ")}</p>}

      {!o.bookable ? (
        <NotOpenYet poll={poll} option={o} />
      ) : o.room_count === 0 ? (
        <p className="rounded-xl bg-sunken px-3 py-2 text-sm text-ink-2">No room for {total > 0 ? "the group" : "you"} is free then.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line">
          {o.rooms.map((r) => (
            <li key={r.space.id} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
              <div className="min-w-0">
                <p className="line-clamp-2 text-sm leading-snug font-medium">{roomName(r.space.name, r.space.location_name)}</p>
                <p className="flex items-center gap-1.5 truncate text-xs text-ink-3">
                  {libraryName(r.space.location_name)} · <PeopleIcon className="size-3" /> {r.space.capacity}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {isAdmin &&
                  (bookedSpaceId === r.space.id ? (
                    <span className="text-xs font-semibold text-accent-deep">Booked ✓</span>
                  ) : (
                    <button onClick={() => onBook(r.space.id)} className="text-xs font-medium text-ink-3 hover:text-ink" title="Tell the group you've booked this room">
                      I booked it
                    </button>
                  ))}
                <BookButton href={r.booking_url} compact />
              </div>
            </li>
          ))}
          {o.room_count > o.rooms.length && (
            <li className="pt-2 text-xs text-ink-3">
              +{o.room_count - o.rooms.length} more {o.room_count - o.rooms.length === 1 ? "room" : "rooms"}
            </li>
          )}
        </ul>
      )}
    </article>
  );
}

/** A day UCL hasn't opened yet: when it should open, how fast rooms go, and a reminder. */
function NotOpenYet({ poll, option }: { poll: Poll; option: PollOption }) {
  const { data: f } = useApi<Forecast>("/insights/forecast", {
    date: option.start.slice(0, 10),
    start: option.start.slice(11),
    people: poll.people,
    location_id: poll.location_ids.length === 1 ? poll.location_ids[0] : null,
  });
  const [now] = useState(() => Date.now());
  const opens = f?.opens_at ? new Date(f.opens_at) : null;
  const future = opens !== null && opens.getTime() > now;
  const when = opens?.toLocaleString("en-GB", { timeZone: "Europe/London", weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  const fast = f?.book_by_hours === -1;
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-sunken px-3 py-2.5 text-sm text-ink-2">
      <p>
        UCL hasn&apos;t opened this day for booking yet
        {future ? (
          <>
            . It should open around <strong className="font-semibold text-ink">{when}</strong>
          </>
        ) : null}
        .
      </p>
      {f && f.book_by_hours !== null && (
        <p className={cx(fast && "font-medium text-accent-deep")}>
          {fast ? "Rooms like this go fast, so book as soon as it opens." : `Once it opens: ${f.advice.toLowerCase()}.`}
        </p>
      )}
      {future && (
        <button
          onClick={() => downloadReminder(poll, opens!)}
          className="self-start rounded-full bg-surface px-3 py-1 text-xs font-medium text-ink-2 shadow-sm hover:text-ink"
        >
          Add a reminder to my calendar
        </button>
      )}
    </div>
  );
}

const icsStamp = (d: Date) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d+/, "");

/** A 15-minute calendar event at the moment booking opens, with an alert. */
function downloadReminder(poll: Poll, at: Date) {
  const end = new Date(at.getTime() + 15 * 60_000);
  saveIcs(`book-${poll.id}`, [
    "BEGIN:VEVENT",
    `UID:${poll.id}-${icsStamp(at)}-open@findaroom`,
    `DTSTAMP:${icsStamp(new Date())}`,
    `DTSTART:${icsStamp(at)}`,
    `DTEND:${icsStamp(end)}`,
    `SUMMARY:${icsEscape(`Book a room: ${poll.title}`)}`,
    `DESCRIPTION:${icsEscape(`UCL should now be taking bookings. Best times: ${location.href}`)}`,
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    "TRIGGER:PT0M",
    `DESCRIPTION:${icsEscape("Book a room")}`,
    "END:VALARM",
    "END:VEVENT",
  ]);
}

const icsEscape = (s: string) => s.replace(/[\\,;]/g, (c) => `\\${c}`).replace(/\n/g, "\\n");

function saveIcs(name: string, event: string[]) {
  const ics = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Find A Room//EN", ...event, "END:VCALENDAR"].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([ics], { type: "text/calendar" }));
  a.download = `${name.replace(/[^\w -]+/g, "").trim() || "event"}.ics`;
  a.click();
  URL.revokeObjectURL(a.href);
}

function BookedBanner({ poll, isAdmin, onUndo }: { poll: Poll; isAdmin: boolean; onUndo: () => void }) {
  const b = poll.booking!;
  const today = isoDay(new Date());
  return (
    <section className="card flex flex-wrap items-center justify-between gap-4 bg-sun/60 p-5 sm:p-6">
      <div className="flex items-center gap-4">
        <span className="grid size-11 place-items-center rounded-2xl bg-brand text-lg text-white">✓</span>
        <div>
          <p className="text-sm text-sun-ink">Booked</p>
          <p className="text-lg font-semibold">
            {dayLabel(b.start.slice(0, 10), today)}, {b.start.slice(11)}–{b.end.slice(11)}
          </p>
          <p className="text-sm text-ink-2">
            {roomName(b.space.name, b.space.location_name)} · {libraryName(b.space.location_name)}
          </p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <button
          onClick={() => downloadIcs(poll)}
          className="rounded-full bg-surface px-4 py-2 text-sm font-semibold text-ink shadow-[0_1px_3px_rgb(var(--shadow-tint)/0.12)] hover:shadow-lift"
        >
          Add to calendar
        </button>
        {isAdmin && (
          <button onClick={onUndo} className="rounded-full px-3 py-2 text-sm text-ink-2 hover:text-ink">
            Undo
          </button>
        )}
      </div>
    </section>
  );
}

/** A one-event .ics file, in London time. Built in the browser; nothing is sent anywhere. */
function downloadIcs(poll: Poll) {
  const b = poll.booking!;
  const stamp = (key: string) => key.replace(/[-:]/g, "") + "00";
  saveIcs(poll.title || "meeting", [
    "BEGIN:VEVENT",
    `UID:${poll.id}-${stamp(b.start)}@findaroom`,
    `DTSTAMP:${icsStamp(new Date())}`,
    `DTSTART;TZID=Europe/London:${stamp(b.start)}`,
    `DTEND;TZID=Europe/London:${stamp(b.end)}`,
    `SUMMARY:${icsEscape(poll.title)}`,
    `LOCATION:${icsEscape(`${roomName(b.space.name, b.space.location_name)}, ${libraryName(b.space.location_name)}, UCL`)}`,
    "END:VEVENT",
  ]);
}

function WhatsAppIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-4" fill="currentColor" aria-hidden>
      <path d="M12 2a10 10 0 00-8.6 15.1L2 22l5-1.3A10 10 0 1012 2zm0 18.2a8.2 8.2 0 01-4.2-1.1l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1112 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1-.7.8-.8 1-.3.2-.5.1a6.7 6.7 0 01-3.3-2.9c-.2-.4.2-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 00-.7.3 3 3 0 00-.9 2.2 5.2 5.2 0 001.1 2.7 11.8 11.8 0 004.5 4c1.7.7 2.3.8 3.2.6a2.7 2.7 0 001.8-1.2 2.2 2.2 0 00.1-1.2c0-.1-.2-.2-.4-.3z" />
    </svg>
  );
}

function SaveIndicator({ state }: { state: SaveState }) {
  const text = { idle: "", saving: "Saving…", saved: "Saved ✓", error: "Not saved" }[state];
  return <span className={cx("text-xs", state === "error" ? "text-accent-deep" : "text-ink-3")}>{text}</span>;
}

function PollSkeleton() {
  return (
    <div className="flex flex-col gap-6">
      <div className="card h-48 p-7">
        <div className="skeleton h-full w-full" />
      </div>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="card skeleton h-96" />
        <div className="card skeleton h-96" />
      </div>
    </div>
  );
}

