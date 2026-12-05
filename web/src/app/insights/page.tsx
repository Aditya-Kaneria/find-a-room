import type { Metadata } from "next";
import { Suspense } from "react";
import { InsightsView } from "@/components/insights-view";

export const metadata: Metadata = { title: "Insights" };

export default function InsightsPage() {
  return (
    <div className="flex flex-col gap-6 pt-6">
      <div className="max-w-2xl">
        <h1 className="text-4xl font-bold tracking-tight">How far ahead to book</h1>
        <p className="mt-2 text-lg text-ink-2">Learned from watching every UCL group room, every 30 minutes.</p>
      </div>
      <Suspense fallback={<div className="card skeleton h-80" />}>
        <InsightsView />
      </Suspense>
    </div>
  );
}
