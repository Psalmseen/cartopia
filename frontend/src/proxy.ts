import { NextResponse, type NextRequest } from "next/server";

import { SAME_ORIGIN_API } from "@/lib/env";
import { forwardedHeaders, withGatewaySecret } from "@/lib/gateway";
import { safeNext } from "@/lib/safe-next";
import { siteGate } from "@/lib/site-gate";
import {
  customDomain,
  customDomainUrl,
  isStoreSlug,
  marketplaceUrl,
  storefrontUrl,
  storeFromHost,
} from "@/lib/storefront-host";

/**
 * Coarse, UX-level routing based on the auth cookies (plan §3).
 * This is NOT the security boundary: the API checks every request. Proxy only avoids
 * flashing pages a visitor can't use, so it decodes the access token without verifying it.
 */
const ACCESS_COOKIE = "cartopia_at";
const REFRESH_COOKIE = "cartopia_rt";
const PERSONA_COOKIE = "cartopia_persona";

const SIGNED_IN_ONLY = [
  "/account",
  "/seller",
  "/admin",
  "/inbox",
  "/notifications",
  "/checkout",
  "/handoff",
];
const GUEST_ONLY = ["/login", "/register", "/forgot-password", "/reset-password"];

const startsWith = (path: string, prefixes: string[]) =>
  prefixes.some((p) => path === p || path.startsWith(`${p}/`));

function rolesFromAccessToken(token: string | undefined): string[] | null {
  if (!token) return null;
  try {
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    if (typeof payload.exp === "number" && payload.exp * 1000 < Date.now()) return null;
    return Array.isArray(payload.roles) ? payload.roles : null;
  } catch {
    return null;
  }
}

// Account, selling and admin pages only exist on the marketplace host.
const MARKETPLACE_ONLY = [...SIGNED_IN_ONLY, ...GUEST_ONLY, "/sell", "/cart"];
// A store's own subdomain handles these itself, in the store's frame. A seller's own domain
// can't share Cartopia's cookies, so there they still go to the marketplace.
const ON_STORE_SUBDOMAIN = [
  "/login",
  "/register",
  "/forgot-password",
  "/reset-password",
  "/cart",
  "/checkout",
  "/account",
  "/inbox",
  "/notifications",
];
// Profile, password and privacy settings stay on the marketplace, where the account lives.
const ALWAYS_ON_MARKETPLACE = ["/account/settings"];
const API_URL =
  process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** Passes a browser's call on to the API, from this address. */
function forwardToApi(request: NextRequest, domain?: string) {
  const { pathname, search } = request.nextUrl;
  // Server-to-server endpoints aren't reachable from a browser.
  if (startsWith(pathname, ["/api/v1/internal"])) return new NextResponse(null, { status: 404 });
  return NextResponse.rewrite(new URL(`${pathname}${search}`, API_URL), {
    request: { headers: forwardedHeaders(request.headers, domain) },
  });
}

/** `{store}.cartopia.ng/...` and a store's own domain render app/(storefront)/s/[store]/...
 *  (plan §5.14). */
function storefrontProxy(request: NextRequest, store: string, domain?: string) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/v1/")) return forwardToApi(request, domain);
  if (
    startsWith(pathname, MARKETPLACE_ONLY) &&
    (domain ||
      !startsWith(pathname, ON_STORE_SUBDOMAIN) ||
      startsWith(pathname, ALWAYS_ON_MARKETPLACE))
  ) {
    return NextResponse.redirect(marketplaceUrl(`${pathname}${search}`));
  }
  // The internal path is never addressable directly (it could show another store on this host).
  if (startsWith(pathname, ["/s"])) {
    return NextResponse.redirect(domain ? customDomainUrl(domain) : storefrontUrl(store));
  }
  const url = request.nextUrl.clone();
  url.pathname = `/s/${store}${pathname === "/" ? "" : pathname}`;
  return NextResponse.rewrite(url);
}

type Resolved = { slug: string; redirect: boolean } | null;

// A short-lived memory of domain lookups, so every file of a page doesn't ask the API again.
const DOMAIN_TTL_MS = 30_000;
const domains = new Map<string, { until: number; found: Resolved }>();

async function resolveDomain(domain: string): Promise<Resolved> {
  const known = domains.get(domain);
  if (known && known.until > Date.now()) return known.found;
  const res = await fetch(
    `${API_URL}/api/v1/storefronts/resolve?host=${encodeURIComponent(domain)}`,
    { cache: "no-store", headers: withGatewaySecret() },
  );
  if (!res.ok && res.status !== 404) throw new Error(`Domain lookup returned ${res.status}`);
  const found: Resolved = res.ok ? await res.json() : null;
  if (domains.size >= 1000) domains.clear(); // made-up host names can't grow it without limit
  domains.set(domain, { until: Date.now() + DOMAIN_TTL_MS, found });
  return found;
}

const plain = (body: string, status: number) =>
  new NextResponse(body, { status, headers: { "content-type": "text/plain; charset=utf-8" } });

async function customDomainProxy(request: NextRequest, domain: string) {
  let found: Resolved;
  try {
    found = await resolveDomain(domain);
  } catch {
    return plain("This store is temporarily unavailable. Please try again shortly.", 503);
  }
  if (!found) return plain("No store is connected to this address.", 404);
  if (found.redirect) {
    // Premium has lapsed: for a while, visitors are sent on to the store's Cartopia address.
    const { pathname, search } = request.nextUrl;
    return NextResponse.redirect(storefrontUrl(found.slug, `${pathname}${search}`), 307);
  }
  return storefrontProxy(request, found.slug, domain);
}

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  // The host's health check may call under any name.
  if (pathname === "/healthz") return NextResponse.next();
  const gated = await siteGate(request);
  if (gated) return gated;
  const host = request.headers.get("host");
  const store = storeFromHost(host);
  if (store) return storefrontProxy(request, store);
  const domain = customDomain(host);
  if (domain) return customDomainProxy(request, domain);
  if (SAME_ORIGIN_API && (pathname.startsWith("/api/v1/") || pathname.startsWith("/media/"))) {
    return forwardToApi(request);
  }
  // A short link from a share picture or a message: /p/ab12cd → the product page.
  const short = /^\/p\/([a-z0-9]{4,8})$/i.exec(pathname);
  if (short) {
    const res = await fetch(`${API_URL}/api/v1/products/short/${short[1]}`, {
      cache: "no-store",
      headers: withGatewaySecret(),
    }).catch(() => null);
    if (res?.ok) {
      const { slug } = (await res.json()) as { slug: string };
      return NextResponse.redirect(
        new URL(`/products/${encodeURIComponent(slug)}`, request.url),
        307,
      );
    }
    if (res && res.status !== 404) return plain("Please try this link again in a moment.", 503);
  }
  // On the marketplace host, send internal storefront paths to the store's own address.
  const [, section, slug, ...rest] = pathname.split("/");
  if (section === "s" && slug && isStoreSlug(slug)) {
    return NextResponse.redirect(storefrontUrl(slug, `/${rest.join("/")}${search}`));
  }
  const signedIn = request.cookies.has(REFRESH_COOKIE);
  // null = unknown (access token expired); the page's client guard re-checks after refresh.
  const roles = rolesFromAccessToken(request.cookies.get(ACCESS_COOKIE)?.value);
  const redirect = (to: string) => NextResponse.redirect(new URL(to, request.url));

  if (!signedIn && startsWith(pathname, SIGNED_IN_ONLY)) {
    return redirect(`/login?next=${encodeURIComponent(pathname + search)}`);
  }
  if (signedIn && startsWith(pathname, GUEST_ONLY) && pathname !== "/reset-password") {
    return redirect(safeNext(request.nextUrl.searchParams.get("next")));
  }
  if (roles && startsWith(pathname, ["/seller"]) && !roles.includes("seller")) {
    return redirect("/sell");
  }
  if (roles && startsWith(pathname, ["/admin"]) && !roles.includes("admin")) {
    return redirect("/");
  }
  if (
    pathname === "/" &&
    request.cookies.get(PERSONA_COOKIE)?.value === "seller" &&
    roles?.includes("seller")
  ) {
    return redirect("/seller");
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|icons/|sw.js|offline|favicon).*)"],
};
