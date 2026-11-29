import "server-only";

import { cacheLife, cacheTag } from "next/cache";

import { serverApiUrl, type PublicProduct } from "@/lib/server-api";

/** Product for SSR. Cached ~1 minute (prices change often); the client refreshes on load. */
export async function getProduct(slug: string): Promise<PublicProduct | null> {
  "use cache";
  cacheLife("minutes");
  cacheTag(`product:${slug}`);
  const res = await fetch(`${serverApiUrl}/api/v1/products/${encodeURIComponent(slug)}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Product API returned ${res.status}`);
  return res.json();
}
