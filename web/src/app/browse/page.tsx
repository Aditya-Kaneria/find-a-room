import type { Metadata } from "next";
import { Suspense } from "react";
import { BrowseView } from "@/components/browse-view";

export const metadata: Metadata = { title: "Browse" };

export default function BrowsePage() {
  return (
    <div className="flex flex-col gap-6 pt-6">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-bold tracking-tight">Browse the day</h1>
        <p className="mt-2 text-lg text-ink-2">Every room&apos;s day at a glance. Click a free slot to book it.</p>
      </div>
      <Suspense fallback={<div className="card skeleton h-96" />}>
        <BrowseView />
      </Suspense>
    </div>
  );
}
