"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "./ui";

const LINKS = [
  { href: "/", label: "Find" },
  { href: "/browse", label: "Browse" },
  { href: "/poll/new", label: "Plan" },
  { href: "/insights", label: "Insights" },
];

export function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2.5" aria-label="Find A Room home">
      <span className="grid size-9 place-items-center rounded-xl bg-brand shadow-[0_6px_14px_-6px_rgb(236_63_85/0.7)]">
        {/* A door, slightly ajar */}
        <svg className="size-5 text-white" viewBox="0 0 20 20" fill="none" aria-hidden>
          <path d="M5 17V4.5A1.5 1.5 0 016.5 3h7A1.5 1.5 0 0115 4.5V17" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
          <path d="M3 17h14" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" />
          <path d="M8 4.2l4.2 1.2v11.4L8 17z" fill="currentColor" opacity="0.9" />
          <circle cx="10.6" cy="10.6" r="0.75" fill="#ec3f55" />
        </svg>
      </span>
      <span className="hidden text-[17px] font-bold tracking-tight whitespace-nowrap sm:inline">Find A Room</span>
    </Link>
  );
}

/** Reads the URL, so it must render inside <Suspense> (dynamic routes like /poll/[id]). */
export function NavLinks() {
  return <NavLinksFor path={usePathname()} />;
}

/** The nav with no item highlighted: the static fallback while the path is unknown. */
export function NavLinksFor({ path }: { path: string | null }) {
  return (
    <nav className="flex items-center gap-1 rounded-full bg-surface/70 p-1 shadow-[0_1px_2px_rgb(var(--shadow-tint)/0.05)] backdrop-blur">
      {LINKS.map((l) => {
        const on =
          path !== null &&
          (l.href === "/" ? path === "/" : path.startsWith(l.href.startsWith("/poll") ? "/poll" : l.href));
        return (
          <Link
            key={l.href}
            href={l.href}
            aria-current={on ? "page" : undefined}
            className={cx(
              "rounded-full px-3 py-1.5 text-sm font-medium transition sm:px-4",
              on ? "bg-inverse text-on-inverse" : "text-ink-2 hover:text-ink",
            )}
          >
            {l.label}
          </Link>
        );
      })}
    </nav>
  );
}
