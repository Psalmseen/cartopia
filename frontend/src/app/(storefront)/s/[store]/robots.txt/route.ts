import { getStorefront } from "@/lib/storefront-data";
import { storeUrl } from "@/lib/storefront-host";

export async function GET(_: Request, ctx: RouteContext<"/s/[store]/robots.txt">) {
  const { store: slug } = await ctx.params;
  const store = await getStorefront(slug);
  if (!store) return new Response("Not found", { status: 404 });
  return new Response(`User-agent: *\nAllow: /\nSitemap: ${storeUrl(store, "/sitemap.xml")}\n`, {
    headers: { "content-type": "text/plain" },
  });
}
