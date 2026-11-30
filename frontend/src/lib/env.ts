import { isStorefrontHost } from "@/lib/storefront-host";

const PUBLIC_API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Public runtime config. `NEXT_PUBLIC_*` values are inlined at build time. */
export const env = {
  /** On a store's subdomain or own domain the browser calls the API on the same origin (proxy.ts forwards
   *  /api/*), which keeps cookies first-party. Everywhere else it calls the API directly. */
  get apiUrl(): string {
    if (typeof window !== "undefined" && isStorefrontHost(window.location.host)) {
      return window.location.origin;
    }
    return PUBLIC_API_URL;
  },
};
