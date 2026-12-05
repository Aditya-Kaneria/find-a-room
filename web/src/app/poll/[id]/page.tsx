import type { Metadata } from "next";
import { Suspense } from "react";
import { PollView } from "@/components/poll-view";

export const metadata: Metadata = { title: "Group poll" };

export default function PollPage() {
  return (
    <div className="pt-6">
      {/* The poll id comes from the URL, so it renders at request time. */}
      <Suspense fallback={<div className="card skeleton h-[480px]" />}>
        <PollView />
      </Suspense>
    </div>
  );
}
