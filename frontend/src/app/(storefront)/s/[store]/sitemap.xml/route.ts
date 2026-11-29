import { getStorefront, getStoreProducts } from "@/lib/storefront-data";
import { storefrontUrl } from "@/lib/storefront-host";

export async function GET(_: Request, ctx: RouteContext<"/s/[store]/sitemap.xml">) {
  const { store } = await ctx.params;
  if (!(await getStorefront(store))) return new Response("Not found", { status: 404 });
  // The first 60 products by popularity; paginate into several sitemaps when stores outgrow it.
  const { items } = await getStoreProducts(store, 60);
  const paths = ["/", "/search", "/about", ...items.map((p) => `/products/${p.slug}`)];
  const body = paths.map((p) => `<url><loc>${storefrontUrl(store, p)}</loc></url>`).join("");
  return new Response(
    `<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${body}</urlset>`,
    { headers: { "content-type": "application/xml" } },
  );
}
