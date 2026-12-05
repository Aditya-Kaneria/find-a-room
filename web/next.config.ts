import type { NextConfig } from "next";

// The Python API (findaroom serve). Locally, Next proxies /api to it, so the
// browser only ever talks to one origin. On Vercel, the root vercel.json routes
// /api to the API service before requests reach Next, so no proxy is needed.
const API_URL = process.env.API_URL ?? (process.env.VERCEL ? null : "http://127.0.0.1:8000");

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return API_URL ? [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }] : [];
  },
};

export default nextConfig;
