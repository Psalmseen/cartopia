import createClient from "openapi-fetch";

import { env } from "@/lib/env";

import type { components, paths } from "./schema";

export type Schemas = components["schemas"];

let refreshing: Promise<boolean> | null = null;

/** One shared refresh call, however many requests hit 401 at the same time. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= fetch(`${env.apiUrl}/api/v1/auth/refresh`, {
    method: "POST",
    credentials: "include",
  })
    .then((r) => r.ok)
    .catch(() => false)
    .finally(() => setTimeout(() => (refreshing = null), 0));
  return refreshing;
}

/** Access tokens live 15 minutes: on a 401, refresh once and replay the request. */
async function fetchWithRefresh(request: Request): Promise<Response> {
  const replay = request.clone();
  const response = await fetch(request);
  if (response.status !== 401 || request.url.includes("/api/v1/auth/")) return response;
  return (await refreshSession()) ? fetch(replay) : response;
}

/**
 * Typed API client generated from the FastAPI OpenAPI schema.
 * Regenerate types after backend changes: `npm run gen:api`.
 * `credentials: "include"` sends the httpOnly auth cookies (plan §2).
 */
export const api = createClient<paths>({
  baseUrl: env.apiUrl,
  credentials: "include",
  fetch: fetchWithRefresh,
});

/** Absolute URL for API resources used directly by the browser (e.g. <img src>). */
export const apiUrl = (path: string) => `${env.apiUrl}${path}`;
