import type { Metadata } from "next";
import { Suspense } from "react";
import { PollCreate } from "@/components/poll-create";

export const metadata: Metadata = { title: "Plan with your group" };

export default function NewPollPage() {
  return (
    <div className="flex flex-col gap-6 pt-6">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-bold tracking-tight">Plan with your group</h1>
        <p className="mt-2 text-lg text-ink-2">
          Everyone marks when they&apos;re free. Find A Room finds the times that work for the most people, with a room free.
        </p>
      </div>
      <Suspense fallback={<div className="card skeleton h-[520px]" />}>
        <PollCreate />
      </Suspense>
    </div>
  );
}
