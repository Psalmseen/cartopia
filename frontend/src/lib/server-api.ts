import "server-only";

import type { components } from "@/lib/api/schema";
import { withGatewaySecret } from "@/lib/gateway";

/** Base URL for server-side fetches (inside Docker this is the internal `api` hostname). */
export const serverApiUrl =
  process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** A server-side call to the API, e.g. `serverFetch("/api/v1/products")`. */
export function serverFetch(path: string, init?: RequestInit) {
  return fetch(`${serverApiUrl}${path}`, { ...init, headers: withGatewaySecret(init?.headers) });
}

export type PublicProduct = components["schemas"]["PublicProductOut"];
