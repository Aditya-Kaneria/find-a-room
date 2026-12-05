import type { Metadata, Viewport } from "next";
import Link from "next/link";
import { Plus_Jakarta_Sans } from "next/font/google";
import { Suspense } from "react";
import { Logo, NavLinks, NavLinksFor } from "@/components/nav";
import { DESCRIPTION, SITE_NAME, SITE_URL } from "@/lib/site";
import "./globals.css";

const jakarta = Plus_Jakarta_Sans({
  variable: "--font-jakarta",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: { default: SITE_NAME, template: `%s · ${SITE_NAME}` },
  description: DESCRIPTION,
  applicationName: SITE_NAME,
  openGraph: { type: "website", siteName: SITE_NAME, title: SITE_NAME, description: DESCRIPTION, locale: "en_GB" },
  twitter: { card: "summary_large_image" },
  appleWebApp: { capable: true, title: SITE_NAME, statusBarStyle: "default" },
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f6efe7" },
    { media: "(prefers-color-scheme: dark)", color: "#16110e" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${jakarta.variable} h-full`}>
      <body className="flex min-h-full flex-col">
        <a
          href="#main"
          className="sr-only rounded-full bg-inverse px-4 py-2 text-sm font-semibold text-on-inverse focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50"
        >
          Skip to content
        </a>
        {/* Soft warm glow behind the header, echoing the brand gradient */}
        <div
          aria-hidden
          className="pointer-events-none fixed inset-x-0 top-0 -z-10 h-[420px] opacity-70"
          style={{
            background:
              "radial-gradient(60% 80% at 15% 0%, var(--glow-1) 0%, transparent 60%), radial-gradient(50% 70% at 90% 0%, var(--glow-2) 0%, transparent 55%)",
          }}
        />
        <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 pt-6 pb-4 sm:px-8">
          <Logo />
          <Suspense fallback={<NavLinksFor path={null} />}>
            <NavLinks />
          </Suspense>
        </header>
        <main id="main" className="mx-auto w-full max-w-6xl flex-1 px-5 pb-16 sm:px-8">{children}</main>
        <footer className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-x-6 gap-y-2 px-5 pb-8 text-xs text-ink-3 sm:px-8">
          <span>Unofficial and not affiliated with UCL. Bookings are made on UCL&apos;s own site.</span>
          <Link href="/about" className="font-medium text-ink-2 hover:text-ink">
            How it works
          </Link>
        </footer>
      </body>
    </html>
  );
}
