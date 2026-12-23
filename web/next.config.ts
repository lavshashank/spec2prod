import type { NextConfig } from "next";

// Built to plain files that the Python server hosts at / (landing page) and /app/ (dashboard).
const nextConfig: NextConfig = { output: "export", trailingSlash: true };

export default nextConfig;
