import "server-only";

import { cacheLife } from "next/cache";

import type { components } from "@/lib/api/schema";
import { serverApiUrl } from "@/lib/server-api";

export async function getSitemap(): Promise<components["schemas"]["SitemapOut"]> {
  "use cache";
  cacheLife("hours");
  const res = await fetch(`${serverApiUrl}/api/v1/seo/sitemap`);
  if (!res.ok) throw new Error(`Sitemap API returned ${res.status}`);
  return res.json();
}

export async function getCategory(
  slug: string,
): Promise<components["schemas"]["CategoryPage"] | null> {
  "use cache";
  cacheLife("hours");
  const res = await fetch(`${serverApiUrl}/api/v1/categories/${encodeURIComponent(slug)}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Category API returned ${res.status}`);
  return res.json();
}
