import { ImageResponse } from "next/og";
import { BRAND_GRADIENT, BrandMark } from "@/lib/brand-image";

export const alt = "Find A Room: free UCL study rooms for your group, and a poll to pick the time";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

// A miniature of the poll grid: darker cells are times more people are free.
const GRID = [
  [0, 1, 2, 1, 0],
  [1, 3, 4, 2, 0],
  [2, 4, 4, 3, 1],
  [1, 2, 3, 2, 1],
  [0, 1, 1, 0, 0],
];
const SHADES = ["#f3ebe2", "#fbd9c6", "#f7a982", "#f2622e", "#a23914"];

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          background: "#f6efe7",
          padding: 72,
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", flexDirection: "column", justifyContent: "space-between", flex: 1 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
            <BrandMark size={72} radius={20} />
            <div style={{ fontSize: 40, fontWeight: 700, color: "#231b16" }}>Find A Room</div>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
            <div style={{ fontSize: 66, fontWeight: 700, color: "#231b16", lineHeight: 1.08, maxWidth: 640 }}>
              A free UCL study room for your group, in seconds.
            </div>
            <div style={{ fontSize: 30, color: "#6b5a4e", maxWidth: 620 }}>
              Live availability, a group poll to pick the time, and how far ahead to book.
            </div>
          </div>
          <div style={{ display: "flex", fontSize: 22, color: "#9a8778" }}>Unofficial · not affiliated with UCL</div>
        </div>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            width: 380,
          }}
        >
          <div
            style={{
              display: "flex",
              flexDirection: "column",
              gap: 10,
              padding: 32,
              borderRadius: 36,
              background: "#ffffff",
              boxShadow: "0 30px 60px -30px rgba(120, 60, 30, 0.35)",
            }}
          >
            {GRID.map((row, i) => (
              <div key={i} style={{ display: "flex", gap: 10 }}>
                {row.map((v, j) => (
                  <div
                    key={j}
                    style={{
                      width: 52,
                      height: 34,
                      borderRadius: 9,
                      background: v === 4 && i === 2 && j === 2 ? BRAND_GRADIENT : SHADES[v],
                    }}
                  />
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
