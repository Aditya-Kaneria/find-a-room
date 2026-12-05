"use client";

import Link from "next/link";

export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <div className="flex flex-col items-center gap-4 pt-20 pb-10 text-center" role="alert">
      <h1 className="text-4xl font-bold tracking-tight">Something went wrong</h1>
      <p className="max-w-md text-lg text-ink-2">That&apos;s on us, not you. Try again, and if it keeps happening, come back in a few minutes.</p>
      <div className="mt-2 flex flex-wrap justify-center gap-3">
        <button onClick={reset} className="rounded-full bg-brand px-5 py-2.5 font-semibold text-white shadow-[0_8px_20px_-8px_rgb(236_63_85/0.7)]">
          Try again
        </button>
        <Link href="/" className="rounded-full bg-surface px-5 py-2.5 font-semibold shadow-[0_1px_2px_rgb(var(--shadow-tint)/0.08)]">
          Go home
        </Link>
      </div>
    </div>
  );
}
