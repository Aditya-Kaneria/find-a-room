import Link from "next/link";

export default function NotFound() {
  return (
    <div className="flex flex-col items-center gap-4 pt-20 pb-10 text-center">
      <p className="text-sm font-semibold tracking-widest text-accent uppercase">404</p>
      <h1 className="text-4xl font-bold tracking-tight">This room doesn&apos;t exist</h1>
      <p className="max-w-md text-lg text-ink-2">
        The link may be mistyped. If it was a group poll, it may have expired: polls are deleted 30 days after their last day.
      </p>
      <div className="mt-2 flex flex-wrap justify-center gap-3">
        <Link href="/" className="rounded-full bg-brand px-5 py-2.5 font-semibold text-white shadow-[0_8px_20px_-8px_rgb(236_63_85/0.7)]">
          Find a room
        </Link>
        <Link href="/poll/new" className="rounded-full bg-surface px-5 py-2.5 font-semibold shadow-[0_1px_2px_rgb(var(--shadow-tint)/0.08)]">
          Start a group poll
        </Link>
      </div>
    </div>
  );
}
