/** Store subdomains (plan §5.14). Pure helpers, shared by proxy.ts, the server and the browser. */

export const ROOT_DOMAIN = process.env.NEXT_PUBLIC_ROOT_DOMAIN || "localhost:3000";

const SLUG = /^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$/;
// Subdomains that are infrastructure, never stores (the API also reserves these slugs).
const NOT_STORES = new Set(["www", "api", "accounts", "stores", "admin", "cdn", "mail"]);

/** "mama-nkechi.cartopia.ng" → "mama-nkechi"; null for the marketplace and anything else. */
export function storeFromHost(host: string | null | undefined, root = ROOT_DOMAIN): string | null {
  if (!host) return null;
  const value = host.toLowerCase();
  const suffix = `.${root.toLowerCase()}`;
  if (!value.endsWith(suffix)) return null;
  const label = value.slice(0, -suffix.length);
  return SLUG.test(label) && !NOT_STORES.has(label) ? label : null;
}

export const isStoreSlug = (value: string) => SLUG.test(value) && !NOT_STORES.has(value);

const scheme = (root: string) => (root.startsWith("localhost") ? "http" : "https");

export const storefrontUrl = (slug: string, path = "/", root = ROOT_DOMAIN) =>
  `${scheme(root)}://${slug}.${root}${path}`;

export const marketplaceUrl = (path = "/", root = ROOT_DOMAIN) =>
  `${scheme(root)}://${root}${path}`;
