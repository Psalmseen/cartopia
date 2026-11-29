import "server-only";

import type { components } from "@/lib/api/schema";

/** Base URL for server-side fetches (inside Docker this is the internal `api` hostname). */
export const serverApiUrl =
  process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export type PublicProduct = components["schemas"]["PublicProductOut"];
