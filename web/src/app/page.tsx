import { Suspense } from "react";
import { BlockCardSkeleton } from "@/components/block-card";
import { FindView } from "@/components/find-view";

export default function FindPage() {
  return (
    <div className="flex flex-col gap-8 pt-6">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">
          Find a room for <span className="text-brand">your group</span>
        </h1>
        <p className="mt-3 text-lg text-ink-2">Every UCL bookable study room, searched at once.</p>
      </div>
      {/* The search reads the URL and the clock, so it renders after the static shell. */}
      <Suspense fallback={<FindFallback />}>
        <FindView />
      </Suspense>
    </div>
  );
}

function FindFallback() {
  return (
    <div className="flex flex-col gap-8">
      <div className="card h-[244px] p-7">
        <div className="skeleton h-full w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: 3 }, (_, i) => (
          <BlockCardSkeleton key={i} />
        ))}
      </div>
    </div>
  );
}
