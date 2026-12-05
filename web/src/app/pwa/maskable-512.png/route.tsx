import { ImageResponse } from "next/og";
import { AppIcon } from "@/lib/brand-image";

// Listed in app/manifest.ts. Rendered once at build time.
export function GET() {
  return new ImageResponse(<AppIcon size={512} maskable />, { width: 512, height: 512 });
}
