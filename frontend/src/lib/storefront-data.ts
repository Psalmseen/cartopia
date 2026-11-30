import "server-only";

import { cacheLife, cacheTag } from "next/cache";

import type { components } from "@/lib/api/schema";
import { serverApiUrl } from "@/lib/server-api";
import { isStoreSlug } from "@/lib/storefront-host";

export type Storefront = components["schemas"]["PublicStorefront"];
type SearchResult = components["schemas"]["ProductSearchResult"];
type Layout = components["schemas"]["StoreLayoutOut"];
type Collection = components["schemas"]["StoreCollection"];

/** Published storefront for SSR. Cached briefly; publishing expires the tag immediately. */
export async function getStorefront(slug: string): Promise<Storefront | null> {
  "use cache";
  cacheLife("minutes");
  cacheTag(`storefront:${slug}`);
  if (!isStoreSlug(slug)) return null;
  const res = await fetch(`${serverApiUrl}/api/v1/storefronts/${slug}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Storefront API returned ${res.status}`);
  return res.json();
}

export async function getStoreProducts(slug: string, limit = 24): Promise<SearchResult> {
  "use cache";
  cacheLife("minutes");
  cacheTag(`storefront:${slug}`);
  const query = new URLSearchParams({ store: slug, sort: "popular", limit: String(limit) });
  const res = await fetch(`${serverApiUrl}/api/v1/products?${query}`);
  if (!res.ok) throw new Error(`Product API returned ${res.status}`);
  return res.json();
}

/** A premium store's page sections, filled in; `sections` is null for the standard layout. */
export async function getStoreLayout(slug: string): Promise<Layout> {
  "use cache";
  cacheLife("minutes");
  cacheTag(`storefront:${slug}`);
  if (!isStoreSlug(slug)) return { sections: null };
  const res = await fetch(`${serverApiUrl}/api/v1/storefronts/${slug}/layout`);
  if (res.status === 404) return { sections: null };
  if (!res.ok) throw new Error(`Storefront API returned ${res.status}`);
  return res.json();
}

export async function getStoreCollection(slug: string, id: string): Promise<Collection | null> {
  "use cache";
  cacheLife("minutes");
  cacheTag(`storefront:${slug}`);
  if (!isStoreSlug(slug) || !/^[a-z0-9-]{4,36}$/.test(id)) return null;
  const res = await fetch(`${serverApiUrl}/api/v1/storefronts/${slug}/collections/${id}`);
  if (res.status === 404) return null;
  if (!res.ok) throw new Error(`Storefront API returned ${res.status}`);
  return res.json();
}
