import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

/** The origin of a configured address, or nothing when it isn't set or isn't an address. */
function originOf(url: string | undefined): string[] {
  try {
    return url ? [new URL(url).origin] : [];
  } catch {
    return [];
  }
}

/** Inline scripts stay allowed: Next streams pages with them, and per-request nonces would turn
 *  every page dynamic. Everything else is limited to this site and the API. */
function contentSecurityPolicy() {
  const configured = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
  const api = originOf(configured);
  // Behind one web server, a store's subdomain still loads photos from the main address.
  const root = process.env.NEXT_PUBLIC_ROOT_DOMAIN;
  const media =
    configured === "same-origin" && root && process.env.NEXT_PUBLIC_STOREFRONTS !== "off"
      ? [`https://${root}`]
      : api;
  const sockets = api.map((o) => o.replace(/^http/, "ws"));
  const errors = originOf(process.env.NEXT_PUBLIC_SENTRY_DSN);
  const policy: Record<string, string[]> = {
    "default-src": ["'self'"],
    "script-src": ["'self'", "'unsafe-inline'", ...(isDev ? ["'unsafe-eval'"] : [])],
    "style-src": ["'self'", "'unsafe-inline'"],
    "img-src": ["'self'", "data:", "blob:", ...media],
    "media-src": ["'self'", "blob:", ...media],
    "font-src": ["'self'"],
    "connect-src": ["'self'", ...api, ...sockets, ...errors],
    "worker-src": ["'self'"],
    "manifest-src": ["'self'"],
    "object-src": ["'none'"],
    "frame-src": ["'none'"],
    "base-uri": ["'self'"],
    "form-action": ["'self'"],
    "frame-ancestors": ["'none'"],
  };
  return Object.entries(policy)
    .map(([name, values]) => `${name} ${values.join(" ")}`)
    .join("; ");
}

const nextConfig: NextConfig = {
  cacheComponents: true,
  partialPrefetching: true,
  output: "standalone",
  poweredByHeader: false,
  // Development only: lets a made-up domain stand in for a seller's own one.
  allowedDevOrigins: ["*.test", "*.*.test"],
  experimental: {
    // Calls forwarded to the API (proxy.ts) may carry a dispute video, and on free hosting may
    // wait about a minute for a sleeping API to wake.
    proxyClientMaxBodySize: "32mb",
    proxyTimeout: 120_000,
    // Only validate instant navigation where a segment opts in with `export const instant = true`
    // (public marketplace/storefront pages). Signed-in areas wait for the session by design.
    instantInsights: { validationLevel: "manual-warning" },
  },
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "Content-Security-Policy", value: contentSecurityPolicy() },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=(), payment=()",
          },
        ],
      },
      {
        source: "/sw.js",
        headers: [
          { key: "Content-Type", value: "application/javascript; charset=utf-8" },
          { key: "Cache-Control", value: "no-cache, no-store, must-revalidate" },
          { key: "Content-Security-Policy", value: "default-src 'self'; script-src 'self'" },
        ],
      },
    ];
  },
};

export default nextConfig;
