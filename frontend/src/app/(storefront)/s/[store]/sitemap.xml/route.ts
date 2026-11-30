import { getStorefront, getStoreLayout, getStoreProducts } from "@/lib/storefront-data";
import { storeUrl } from "@/lib/storefront-host";

export async function GET(_: Request, ctx: RouteContext<"/s/[store]/sitemap.xml">) {
  const { store: slug } = await ctx.params;
  const store = await getStorefront(slug);
  if (!store) return new Response("Not found", { status: 404 });
  // The first 60 products by popularity; paginate into several sitemaps when stores outgrow it.
  const { items } = await getStoreProducts(slug, 60);
  const { sections } = await getStoreLayout(slug);
  const collections = (sections ?? [])
    .filter((s) => s.section.type === "collection" && s.products?.length)
    .map((s) => `/collections/${s.section.id}`);
  const paths = ["/", "/search", "/about", ...collections].concat(
    items.map((p) => `/products/${p.slug}`),
  );
  const body = paths.map((p) => `<url><loc>${storeUrl(store, p)}</loc></url>`).join("");
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${body}</urlset>`,
    { headers: { "content-type": "application/xml" } },
  );
}
