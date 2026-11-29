import { storefrontUrl } from "@/lib/storefront-host";

export async function GET(_: Request, ctx: RouteContext<"/s/[store]/robots.txt">) {
  const { store } = await ctx.params;
  return new Response(
    `User-agent: *\nAllow: /\nSitemap: ${storefrontUrl(store, "/sitemap.xml")}\n`,
    { headers: { "content-type": "text/plain" } },
  );
}
