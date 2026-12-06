import path from "node:path";

import type { NextConfig } from "next";

// The FastAPI backend (../backend). The browser only talks to /api/* on
// this origin; Next proxies it, so there is no CORS to configure.
// The backend serves its API under /api/v1 (port 8000 by default; or set BACKEND_URL).
const BACKEND_URL = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  experimental: {
    agentFeedback: true,
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    // the repository: ../shared (the voice client, also used by the desktop) is part of the app
    root: path.join(__dirname, ".."),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${BACKEND_URL}/api/v1/:path*` }];
  },
};

export default nextConfig;
