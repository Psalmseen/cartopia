import { isStorefrontHost } from "@/lib/storefront-host";

const CONFIGURED = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** "same-origin": the browser calls the API through this web server (proxy.ts forwards it), for
 *  hosts where the two can't share cookies. */
export const SAME_ORIGIN_API = CONFIGURED === "same-origin";

/** Public runtime config. `NEXT_PUBLIC_*` values are inlined at build time. */
export const env = {
  /** On a store's subdomain or own domain the browser calls the API on the same origin (proxy.ts forwards
   *  /api/*), which keeps cookies first-party. Everywhere else it calls the API directly. */
  get apiUrl(): string {
    if (typeof window !== "undefined") {
      if (SAME_ORIGIN_API || isStorefrontHost(window.location.host)) return window.location.origin;
    }
    return SAME_ORIGIN_API ? "" : CONFIGURED;
  },
};
