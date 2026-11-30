import type { MetadataRoute } from "next";

import { marketplaceUrl } from "@/lib/storefront-host";

/** The marketplace's robots file (each store address has its own, see the storefront routes). */
export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      // Signed-in pages and steps of a purchase: nothing there to find in a search.
      disallow: [
        "/account",
        "/seller/",
        "/admin",
        "/inbox",
        "/notifications",
        "/cart",
        "/checkout",
        "/handoff",
        "/reset-password",
      ],
    },
    sitemap: marketplaceUrl("/sitemap.xml"),
  };
}
