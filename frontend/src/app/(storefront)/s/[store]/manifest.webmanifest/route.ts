import type { MetadataRoute } from "next";

import { getStorefront } from "@/lib/storefront-data";
import { buildTheme, type Brand } from "@/lib/theme";

/** Each store installs as its own app (plan §5.14). Served at /manifest.webmanifest on the
 *  store's address via proxy.ts. */
export async function GET(_: Request, ctx: RouteContext<"/s/[store]/manifest.webmanifest">) {
  const { store: slug } = await ctx.params;
  const store = await getStorefront(slug);
  if (!store) return new Response("Not found", { status: 404 });

  const brand = store.config.brand as Brand;
  const theme = buildTheme(brand);
  const tokens = brand.mode === "dark" ? theme.dark : theme.light;
  const icon = (size: number, purpose: "any" | "maskable") => ({
    src: `/api/v1/storefronts/${slug}/icon/${size}.png`,
    sizes: `${size}x${size}`,
    type: "image/png",
    purpose,
  });
  const manifest: MetadataRoute.Manifest = {
    id: "/",
    name: store.store_name,
    short_name: shortName(store.store_name),
    description: store.config.content?.tagline || `Shop ${store.store_name}`,
    start_url: "/",
    scope: "/",
    display: "standalone",
    background_color: tokens.background,
    theme_color: tokens.primary,
    icons: [icon(192, "any"), icon(512, "any"), icon(192, "maskable"), icon(512, "maskable")],
  };
  return Response.json(manifest, { headers: { "content-type": "application/manifest+json" } });
}

/** Home-screen labels get cut off beyond about 12 characters: keep whole words. */
function shortName(name: string) {
  if (name.length <= 12) return name;
  let out = "";
  for (const word of name.split(/\s+/)) {
    if (`${out} ${word}`.trim().length > 12) break;
    out = `${out} ${word}`.trim();
  }
  return out || name.slice(0, 12);
}
