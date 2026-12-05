import type { Metadata } from "next";
import Link from "next/link";

export const metadata: Metadata = {
  title: "How it works",
  description: "Where Find A Room's data comes from, how the forecasts work, and what happens to your poll answers.",
};

const SECTIONS: { id: string; title: string; body: React.ReactNode }[] = [
  {
    id: "what",
    title: "What it is",
    body: (
      <>
        <p>
          UCL&apos;s room booking site shows one library, one room type and one day at a time. Find A Room searches every bookable group
          room at once, for your group size and how long you need, then sends you to UCL&apos;s own page to book.
        </p>
        <p>It&apos;s an unofficial student project and isn&apos;t affiliated with UCL. Bookings are always made on UCL&apos;s site, with your UCL login.</p>
      </>
    ),
  },
  {
    id: "data",
    title: "Where the data comes from",
    body: (
      <>
        <p>
          Everything comes from UCL&apos;s public booking pages (LibCal), the same pages you see in a browser. There are two ways it&apos;s read:
        </p>
        <ul>
          <li>
            <strong>Live:</strong> when you search, availability is fetched from UCL, so results are current. Each fetch is shared by everyone
            for 3 minutes, so UCL gets about one request per room type every few minutes however busy the site is.
          </li>
          <li>
            <strong>History:</strong> every 30 minutes, a collector records which slots are free and which got booked, and when. That&apos;s
            what the forecasts learn from.
          </li>
        </ul>
        <p>UCL only opens a few days ahead, so Find and Browse can only show those days.</p>
      </>
    ),
  },
  {
    id: "forecasts",
    title: "How the forecasts work",
    body: (
      <>
        <p>
          For every finished slot, the history says whether it was still free a day before, an hour before, and so on. Put together, that
          gives the chance a room is still free <em>h</em> hours ahead, for each library, time of day, weekday or weekend, and room size.
        </p>
        <ul>
          <li>
            <strong>Term time matters.</strong> Each day is tagged with its part of UCL&apos;s year: term, reading week, the exam term,
            holidays or closure. Forecasts use the same part of the year as the day you&apos;re booking for.
          </li>
          <li>
            <strong>Planning for a bad day.</strong> &ldquo;Book at least 2 days ahead&rdquo; means that even on a busier-than-usual day,
            more than half the rooms are still free that far ahead. It uses the low end of the estimate, not the average.
          </li>
          <li>
            <strong>Little data, careful answers.</strong> Where there isn&apos;t much history (a small library, a rare room size), the
            estimate leans on the wider pattern instead of guessing from a handful of slots. Recent weeks count more than old ones.
          </li>
          <li>
            <strong>Checked against reality.</strong> Every day, the forecasts are re-run for past weeks using only the data from before
            each week, and compared with what actually happened. The results are on the{" "}
            <Link href="/insights">Insights page</Link>.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: "polls",
    title: "Group polls and your data",
    body: (
      <>
        <p>
          Polls need no account. Whoever has the link can add their name and times. Your browser keeps a private key that lets you change
          your own answer; the creator&apos;s browser keeps one that lets them edit, close or delete the poll.
        </p>
        <ul>
          <li>A poll and everyone&apos;s answers are deleted 30 days after its last day, or straight away if the creator deletes it.</li>
          <li>No IP addresses are stored. To stop spam, requests are counted against a one-way scrambled version that expires within a day.</li>
          <li>There are no ads, trackers or analytics cookies. Your remembered search filters stay in your own browser.</li>
        </ul>
      </>
    ),
  },
  {
    id: "limits",
    title: "Good to know",
    body: (
      <ul>
        <li>Results can be up to 3 minutes old. If a room has just gone, UCL&apos;s page will say so when you try to book.</li>
        <li>Some rooms are only for certain students (for example postgraduates). UCL&apos;s booking page has the rules for each room.</li>
        <li>Forecasts describe the past. Exam season or a new library opening can change things faster than the history catches up.</li>
      </ul>
    ),
  },
];

export default function AboutPage() {
  return (
    <div className="flex flex-col gap-8 pt-6">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-bold tracking-tight">How it works</h1>
        <p className="mt-2 text-lg text-ink-2">Where the data comes from, how the forecasts are made, and what happens to your answers.</p>
      </div>
      <div className="grid items-start gap-6 lg:grid-cols-[200px_minmax(0,1fr)]">
        <nav aria-label="On this page" className="hidden flex-col gap-1 text-sm lg:sticky lg:top-6 lg:flex">
          {SECTIONS.map((s) => (
            <a key={s.id} href={`#${s.id}`} className="rounded-full px-3 py-1.5 text-ink-2 hover:bg-surface hover:text-ink">
              {s.title}
            </a>
          ))}
        </nav>
        <div className="flex max-w-3xl flex-col gap-4">
          {SECTIONS.map((s) => (
            <section key={s.id} id={s.id} aria-labelledby={`${s.id}-title`} className="card scroll-mt-6 p-6 sm:p-8">
              <h2 id={`${s.id}-title`} className="text-xl font-semibold tracking-tight">
                {s.title}
              </h2>
              <div className="prose-warm mt-3">{s.body}</div>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
