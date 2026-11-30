/** Store subdomains (plan §5.14). Pure helpers, shared by proxy.ts, the server and the browser. */

export const ROOT_DOMAIN = process.env.NEXT_PUBLIC_ROOT_DOMAIN || "localhost:3000";

/** Off on a host with no wildcard domain: no address is a store's, and store
 *  links lead to the marketplace instead. */
const STOREFRONTS_OFF = process.env.NEXT_PUBLIC_STOREFRONTS === "off";

const SLUG = /^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$/;
// Subdomains that are infrastructure, never stores (the API also reserves these slugs).
const NOT_STORES = new Set(["www", "api", "accounts", "stores", "admin", "cdn", "mail"]);

/** "mama-nkechi.cartopia.ng" → "mama-nkechi"; null for the marketplace and anything else. */
export function storeFromHost(host: string | null | undefined, root = ROOT_DOMAIN): string | null {
  if (STOREFRONTS_OFF || !host) return null;
  const value = host.toLowerCase();
  const suffix = `.${root.toLowerCase()}`;
  if (!value.endsWith(suffix)) return null;
  const label = value.slice(0, -suffix.length);
  return SLUG.test(label) && !NOT_STORES.has(label) ? label : null;
}

export const isStoreSlug = (value: string) => SLUG.test(value) && !NOT_STORES.has(value);

const scheme = (root: string) => (root.startsWith("localhost") ? "http" : "https");

export const marketplaceUrl = (path = "/", root = ROOT_DOMAIN) =>
  `${scheme(root)}://${root}${path}`;

export const storefrontUrl = (slug: string, path = "/", root = ROOT_DOMAIN) => {
  if (STOREFRONTS_OFF) return marketplaceUrl(path === "/" ? `/search?store=${slug}` : path, root);
  return `${scheme(root)}://${slug}.${root}${path}`;
};

/** "shop.mamankechi.com:443" → "shop.mamankechi.com" when it's a seller's own domain: a real
 *  name that isn't Cartopia's. IP addresses and bare names are the marketplace. */
export function customDomain(host: string | null | undefined, root = ROOT_DOMAIN): string | null {
  const name = host?.toLowerCase().split(":")[0].replace(/\.$/, "");
  const ours = root.toLowerCase().split(":")[0];
  if (
    STOREFRONTS_OFF ||
    !name ||
    !name.includes(".") ||
    name.startsWith("[") ||
    /^[\d.]+$/.test(name)
  )
    return null;
  return name === ours || name.endsWith(`.${ours}`) || name.endsWith(".localhost") ? null : name;
}

/** Any address that serves a single store: its subdomain or its own domain. */
export const isStorefrontHost = (host: string | null | undefined, root = ROOT_DOMAIN) =>
  !!(storeFromHost(host, root) || customDomain(host, root));

/** An address on a seller's own domain (development keeps the local port). */
export function customDomainUrl(domain: string, path = "/", root = ROOT_DOMAIN) {
  const port = root.split(":")[1];
  return `${scheme(root)}://${domain}${port ? `:${port}` : ""}${path}`;
}

/** The store's main address: its own domain while that works, otherwise its subdomain. */
export const storeUrl = (
  store: { slug: string; domain?: string | null },
  path = "/",
  root = ROOT_DOMAIN,
) =>
  store.domain ? customDomainUrl(store.domain, path, root) : storefrontUrl(store.slug, path, root);
