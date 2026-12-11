import path from "node:path";
import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

/**
 * Isolate `next dev` artifacts into `.next-dev` so running `next build` (which writes
 * production chunks into `.next`) never overwrites an active dev server's chunk runtime
 * (`Cannot find module './<id>.js'`). Production/Docker/Vercel continue using `.next`.
 */
export default function createNextConfig(phase: string): NextConfig {
  return {
    distDir: phase === PHASE_DEVELOPMENT_SERVER ? ".next-dev" : ".next",
    reactStrictMode: true,
    poweredByHeader: false,
    output: process.env.NEXT_OUTPUT_STANDALONE === "true" ? "standalone" : undefined,
    outputFileTracingRoot: path.join(__dirname),
    experimental: {
      optimizePackageImports: ["lucide-react"],
    },
    images: {
      unoptimized: false,
    },
    async headers() {
      return [
        {
          source: "/(.*)",
          headers: [
            { key: "X-Content-Type-Options", value: "nosniff" },
            { key: "X-Frame-Options", value: "DENY" },
            { key: "Cross-Origin-Opener-Policy", value: "same-origin-allow-popups" },
            { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
            {
              key: "Permissions-Policy",
              value: "camera=(self), microphone=(self), geolocation=()",
            },
          ],
        },
      ];
    },
    async rewrites() {
      // Optional same-origin API proxy when deploying frontend & backend on separate domains:
      // Set NEXT_PUBLIC_API_BASE_URL=/api/v1 and server-only INTERNAL_API_ORIGIN=https://api.example.com
      const internalApiOrigin = process.env.INTERNAL_API_ORIGIN?.replace(/\/+$/, "");
      if (!internalApiOrigin) {
        return [];
      }
      return [
        {
          source: "/api/v1/:path*",
          destination: `${internalApiOrigin}/api/v1/:path*`,
        },
      ];
    },
  };
}
