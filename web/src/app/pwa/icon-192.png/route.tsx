import { ImageResponse } from "next/og";
import { AppIcon } from "@/lib/brand-image";

// Listed in app/manifest.ts. Rendered once at build time.
export function GET() {
  return new ImageResponse(<AppIcon size={192} />, { width: 192, height: 192 });
}
