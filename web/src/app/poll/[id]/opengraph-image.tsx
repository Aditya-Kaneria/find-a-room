import { ImageResponse } from "next/og";
import { shortDay } from "@/lib/format";
import { BRAND_GRADIENT, BrandMark } from "@/lib/brand-image";
import { getPollPreview } from "@/lib/server-api";

export const alt = "A Find A Room group poll";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

const SHADES = ["#f3ebe2", "#fbd9c6", "#f7a982", "#f2622e", "#a23914"];
const GRID = [
  [0, 1, 2, 1],
  [1, 3, 4, 2],
  [2, 4, 4, 3],
  [1, 2, 3, 1],
];

/** The link preview for one poll: its title, dates and group size. */
export default async function PollImage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const p = await getPollPreview(id);
  const title = p?.title ?? "You're invited to a group poll";
  const when = p ? (p.date_from === p.date_to ? shortDay(p.date_from) : `${shortDay(p.date_from)} – ${shortDay(p.date_to)}`) : null;
  const long = title.length > 34;

  return new ImageResponse(
    (
      <div style={{ width: "100%", height: "100%", display: "flex", background: "#f6efe7", padding: 72, fontFamily: "sans-serif" }}>
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", flex: 1 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 18 }}>
            <BrandMark size={60} radius={17} />
            <div style={{ fontSize: 34, fontWeight: 700, color: "#231b16" }}>Find A Room</div>
            <div style={{ fontSize: 26, color: "#9a8778", marginLeft: 6 }}>· group poll</div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 22 }}>
            <div style={{ fontSize: long ? 60 : 76, fontWeight: 700, color: "#231b16", lineHeight: 1.06, maxWidth: 660 }}>{title}</div>
            {p && (
              <div style={{ display: "flex", gap: 14 }}>
                {[when, `${p.people} people`, p.answers ? `${p.answers} answered` : null].filter(Boolean).map((t) => (
                  <div key={t} style={{ display: "flex", fontSize: 28, color: "#5f544b", background: "#ffffff", borderRadius: 999, padding: "10px 24px" }}>
                    {t}
                  </div>
                ))}
              </div>
            )}
          </div>
          <div style={{ display: "flex", fontSize: 28, fontWeight: 600, color: "#d94b1c" }}>
            {p?.closed ? "This poll is closed" : "Mark when you're free. No sign-up."}
          </div>
        </div>
        <div style={{ display: "flex", alignItems: "center", justifyContent: "center", width: 340 }}>
          <div style={{ display: "flex", flexDirection: "column", gap: 10, padding: 30, borderRadius: 34, background: "#ffffff", boxShadow: "0 30px 60px -30px rgba(120, 60, 30, 0.35)" }}>
            {GRID.map((row, i) => (
              <div key={i} style={{ display: "flex", gap: 10 }}>
                {row.map((v, j) => (
                  <div key={j} style={{ width: 56, height: 38, borderRadius: 9, background: v === 4 && i === 2 && j === 1 ? BRAND_GRADIENT : SHADES[v] }} />
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
    ),
    size,
  );
}
