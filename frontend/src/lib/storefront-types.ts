import type { Schemas } from "@/lib/api/client";

/** What the storefront components need: the public API response, or the editor's draft. */
export type StoreView = Pick<
  Schemas["PublicStorefront"],
  "slug" | "store_name" | "city" | "state" | "config" | "categories"
>;
export type StoreConfig = Schemas["StorefrontConfigOut"];
