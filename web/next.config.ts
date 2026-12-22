import type { NextConfig } from "next";

// The browser talks to /api/*; Next proxies it to the FastAPI server, so no
// CORS setup is needed in development or behind one domain in production.
const API_URL = process.env.API_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    // Pin the project root to this folder, so a stray lockfile in a parent
    // folder (e.g. the user's home directory) is not mistaken for the root.
    root: __dirname,
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/api/:path*` }];
  },
};

export default nextConfig;
