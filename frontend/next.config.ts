import type { NextConfig } from "next";

// Browser calls same-origin /api/* and /health; Next proxies them to the FastAPI backend.
// Note: rewrites are resolved when `next dev` / `next build` starts, so set PRODOC_API_URL then.
const API_URL = (process.env.PRODOC_API_URL || "http://localhost:8000").replace(/\/$/, "");

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${API_URL}/api/:path*` },
      { source: "/health", destination: `${API_URL}/health` },
      // FastAPI's interactive reference, served same-origin through the proxy.
      { source: "/docs", destination: `${API_URL}/docs` },
      { source: "/docs/:path*", destination: `${API_URL}/docs/:path*` },
      { source: "/openapi.json", destination: `${API_URL}/openapi.json` },
    ];
  },
};

export default nextConfig;
