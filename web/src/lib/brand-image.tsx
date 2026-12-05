// The logo for generated images (icons, link previews). These render with
// next/og, which supports inline styles and basic SVG, not Tailwind classes.

export const BRAND_GRADIENT = "linear-gradient(135deg, #f2622e 0%, #ec3f55 100%)";

/** The door mark from the header logo, on the brand gradient. */
export function BrandMark({ size, radius }: { size: number; radius: number }) {
  const door = Math.round(size * 0.58);
  return (
    <div
      style={{
        width: size,
        height: size,
        borderRadius: radius,
        backgroundImage: BRAND_GRADIENT,
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <svg width={door} height={door} viewBox="0 0 20 20" fill="none">
        <path d="M5 17V4.5A1.5 1.5 0 016.5 3h7A1.5 1.5 0 0115 4.5V17" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
        <path d="M3 17h14" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
        <path d="M8 4.2l4.2 1.2v11.4L8 17z" fill="#fff" fillOpacity="0.92" />
        <circle cx="10.6" cy="10.6" r="0.8" fill="#ec3f55" />
      </svg>
    </div>
  );
}

/**
 * A square app icon for the web app manifest. "maskable" fills the whole square
 * and keeps the door inside the central safe zone, so launchers can crop it to
 * a circle or squircle.
 */
export function AppIcon({ size, maskable = false }: { size: number; maskable?: boolean }) {
  if (!maskable) return <BrandMark size={size} radius={Math.round(size * 0.22)} />;
  const door = Math.round(size * 0.46);
  return (
    <div style={{ width: size, height: size, backgroundImage: BRAND_GRADIENT, display: "flex", alignItems: "center", justifyContent: "center" }}>
      <svg width={door} height={door} viewBox="0 0 20 20" fill="none">
        <path d="M5 17V4.5A1.5 1.5 0 016.5 3h7A1.5 1.5 0 0115 4.5V17" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
        <path d="M3 17h14" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
        <path d="M8 4.2l4.2 1.2v11.4L8 17z" fill="#fff" fillOpacity="0.92" />
        <circle cx="10.6" cy="10.6" r="0.8" fill="#ec3f55" />
      </svg>
    </div>
  );
}
