import type { NextConfig } from "next";

const config: NextConfig = {
  poweredByHeader: false,
  // A multi-step agent request can outlast Next.js's default 30-second proxy timeout.
  experimental: { proxyTimeout: 120_000 },
  async rewrites() {
    const api = process.env.INTERNAL_API_URL ?? "http://api:8000";
    return [{ source: "/api/v1/:path*", destination: `${api}/api/v1/:path*` }];
  },
};

export default config;
