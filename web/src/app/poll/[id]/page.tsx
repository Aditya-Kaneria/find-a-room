import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";
import { PollView } from "@/components/poll-view";
import { shortDay } from "@/lib/format";
import { getPollPreview } from "@/lib/server-api";
import { SITE_NAME } from "@/lib/site";

const DESCRIPTION = "Mark when you're free. Find A Room picks the time that suits the most people, with a room free. No sign-up.";

// Per-poll title and description, so a shared link previews as "Revision session ·
// Mon 14 – Wed 16 Dec" in WhatsApp. Chat apps' crawlers get it in the <head>;
// browsers get the page straight away and the metadata streams in.
export async function generateMetadata({ params }: PageProps<"/poll/[id]">): Promise<Metadata> {
  const { id } = await params;
  const p = await getPollPreview(id);
  const title = p ? p.title : "Group poll";
  const when = p ? (p.date_from === p.date_to ? shortDay(p.date_from) : `${shortDay(p.date_from)} – ${shortDay(p.date_to)}`) : null;
  const description = p
    ? `${when} · ${p.people} people. ${p.closed ? "This poll is closed." : "Mark when you're free; no sign-up."}`
    : DESCRIPTION;
  return {
    title,
    description,
    // The image comes from ./opengraph-image.tsx.
    openGraph: { type: "website", siteName: SITE_NAME, title: p ? `${p.title} · group poll` : "You're invited to a group poll", description },
    twitter: { card: "summary_large_image" },
    robots: { index: false }, // polls are private to whoever has the link
  };
}

/** Marks the page as rendered per request, which the per-poll metadata needs. */
async function PerRequest() {
  await connection();
  return null;
}

export default function PollPage() {
  return (
    <div className="pt-6">
      <Suspense fallback={null}>
        <PerRequest />
      </Suspense>
      <Suspense fallback={<div className="card skeleton h-[480px]" />}>
        <PollView />
      </Suspense>
    </div>
  );
}
