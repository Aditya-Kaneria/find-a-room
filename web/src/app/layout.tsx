import type { Metadata } from "next";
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
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${jakarta.variable} h-full`}>
      <body className="flex min-h-full flex-col">
        {/* Soft warm glow behind the header, echoing the brand gradient */}
        <div
          aria-hidden
          className="pointer-events-none fixed inset-x-0 top-0 -z-10 h-[420px] opacity-70"
          style={{
            background:
              "radial-gradient(60% 80% at 15% 0%, #ffe3d3 0%, transparent 60%), radial-gradient(50% 70% at 90% 0%, #ffe0e4 0%, transparent 55%)",
          }}
        />
        <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-4 px-5 pt-6 pb-4 sm:px-8">
          <Logo />
          <Suspense fallback={<NavLinksFor path={null} />}>
            <NavLinks />
          </Suspense>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-5 pb-16 sm:px-8">{children}</main>
        <footer className="mx-auto w-full max-w-6xl px-5 pb-8 text-xs text-ink-3 sm:px-8">
          Unofficial and not affiliated with UCL. Bookings are made on UCL&apos;s own site.
        </footer>
      </body>
    </html>
  );
}
