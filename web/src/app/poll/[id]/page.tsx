import type { Metadata } from "next";
import { Suspense } from "react";
import { PollView } from "@/components/poll-view";
import { PREVIEW_IMAGE, SITE_NAME } from "@/lib/site";

const DESCRIPTION = "Mark when you're free. Find A Room picks the time that suits the most people, with a room free. No sign-up.";

// Static on purpose: per-poll titles would force the page to render per request.
export const metadata: Metadata = {
  title: "Group poll",
  description: DESCRIPTION,
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    title: "You're invited to a group poll",
    description: DESCRIPTION,
    images: [PREVIEW_IMAGE],
  },
  twitter: { card: "summary_large_image", images: [PREVIEW_IMAGE] },
  robots: { index: false }, // polls are private to whoever has the link
};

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
