"use client";

import { type Block, useFeatureLabels } from "@/lib/api";
import { duration, libraryName, minuteOfDay, roomName, time } from "@/lib/format";
import { BookButton, PeopleIcon, Pill } from "./ui";

const TRACK_START = 7 * 60;
const TRACK_END = 24 * 60;

/** Where the free block sits in the day, so "evening" vs "lunchtime" is visible at a glance. */
function DayTrack({ start, end }: { start: string; end: string }) {
  const s = minuteOfDay(start);
  const e = minuteOfDay(end) || TRACK_END; // a block ending at midnight
  const lo = Math.min(TRACK_START, s);
  const span = TRACK_END - lo;
  const left = ((s - lo) / span) * 100;
  const width = Math.max(2, ((e - s) / span) * 100);
  return (
    <div className="relative h-1.5 w-full rounded-full bg-sunken" aria-hidden>
      {[12, 18].map((h) => (
        <span key={h} className="absolute top-0 h-full w-px bg-line-strong" style={{ left: `${((h * 60 - lo) / span) * 100}%` }} />
      ))}
      <span className="absolute top-0 h-full rounded-full bg-brand" style={{ left: `${left}%`, width: `${width}%` }} />
    </div>
  );
}

export function BlockCard({ block, people, delay = 0 }: { block: Block; people: number; delay?: number }) {
  const { space } = block;
  const roomy = space.capacity >= people + 4;
  const labels = useFeatureLabels();
  const features = (space.features ?? []).map((f) => labels[f]).filter(Boolean);
  return (
    <article
      className="card rise group flex flex-col gap-4 p-5 transition-shadow hover:shadow-lift"
      style={{ animationDelay: `${delay}ms` }}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-2xl font-semibold tracking-tight tabular">
            {time(block.start)}
            <span className="mx-1.5 font-normal text-ink-3">–</span>
            {time(block.end)}
          </p>
          <p className="mt-0.5 text-sm text-ink-3">{duration(block.minutes)} free</p>
        </div>
        <span
          className="inline-flex items-center gap-1 rounded-full bg-sunken px-2.5 py-1 text-xs font-medium text-ink-2"
          title={roomy ? "Plenty of space for your group" : undefined}
        >
          <PeopleIcon />
          {space.capacity}
        </span>
      </div>

      <DayTrack start={block.start} end={block.end} />

      <div className="flex flex-1 flex-col justify-end gap-3">
        <h3 className="line-clamp-2 leading-snug font-semibold" title={space.name}>
          {roomName(space.name, space.location_name)}
        </h3>
        {features.length > 0 && <p className="-mt-2 text-xs text-ink-3">{features.join(" · ")}</p>}
        <div className="flex items-center justify-between gap-3">
          <div className="flex min-w-0 items-center gap-2">
            <p className="truncate text-sm text-ink-2">{libraryName(space.location_name)}</p>
            {/postgraduate/i.test(space.location_name) && <Pill tone="sun">Postgrads</Pill>}
          </div>
          <BookButton href={block.booking_url} compact />
        </div>
      </div>
    </article>
  );
}

export function BlockCardSkeleton() {
  return (
    <div className="card flex flex-col gap-4 p-5">
      <div className="skeleton h-7 w-40" />
      <div className="skeleton h-1.5 w-full" />
      <div className="flex justify-between">
        <div className="flex flex-col gap-2">
          <div className="skeleton h-4 w-44" />
          <div className="skeleton h-3.5 w-28" />
        </div>
        <div className="skeleton h-8 w-28 rounded-full" />
      </div>
    </div>
  );
}
