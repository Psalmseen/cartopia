import type { MetadataRoute } from "next";
import { connection } from "next/server";

import { getSitemap } from "@/lib/seo-data";
import { marketplaceUrl } from "@/lib/storefront-host";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  await connection(); // built on request, so building the app doesn't need the API
  const { categories, products } = await getSitemap();
  return [
    ...["/", "/search", "/sell"].map((path) => ({ url: marketplaceUrl(path) })),
    ...categories.map((slug) => ({ url: marketplaceUrl(`/categories/${slug}`) })),
    ...products.map((p) => ({
      url: marketplaceUrl(`/products/${p.slug}`),
      lastModified: p.updated_at,
    })),
  ];
}
