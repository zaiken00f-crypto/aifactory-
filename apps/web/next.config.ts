import path from "node:path";
import type { NextConfig } from "next";

const apiUrl = process.env.API_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  outputFileTracingRoot: path.join(__dirname, "../.."),
  // Compression would buffer server-sent events; the reverse proxy compresses in production.
  compress: false,
  poweredByHeader: false,
  async rewrites() {
    // In production Caddy routes /api straight to the API; this covers local development.
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default config;
