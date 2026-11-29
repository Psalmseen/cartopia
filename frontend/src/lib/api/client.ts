import createClient from "openapi-fetch";

import { env } from "@/lib/env";

import type { paths } from "./schema";

/**
 * Typed API client generated from the FastAPI OpenAPI schema.
 * Regenerate types after backend changes: `npm run gen:api`.
 * `credentials: "include"` sends the httpOnly auth cookies (plan §2).
 */
export const api = createClient<paths>({
  baseUrl: env.apiUrl,
  credentials: "include",
});
