"use client";

import { useEffect, useState } from "react";
import type { Freshness as F } from "@/lib/api";
import { ago, shortDay } from "@/lib/format";

/** "Live · checked 1 min ago". Reads the clock, so render it inside <Suspense>. */
export function Freshness({ data }: { data: F | undefined }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  if (!data?.as_of) return null;
  const live = data.source === "live";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-ink-3">
      <span className="inline-flex items-center gap-1.5">
        <span className={`relative flex size-2 ${live ? "" : "opacity-60"}`}>
          {live && <span className="absolute inline-flex size-full animate-ping rounded-full bg-[#3fb27f] opacity-50" />}
          <span className={`relative inline-flex size-2 rounded-full ${live ? "bg-[#3fb27f]" : "bg-ink-3"}`} />
        </span>
        {live ? "Live from UCL" : "Saved data"} · checked {ago(data.as_of, now)}
      </span>
      {data.bookable_until && <span>Bookable until {shortDay(data.bookable_until)}</span>}
    </div>
  );
}
