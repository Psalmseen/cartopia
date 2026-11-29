import { NextResponse, type NextRequest } from "next/server";

import { isStoreSlug, marketplaceUrl, storefrontUrl, storeFromHost } from "@/lib/storefront-host";

/**
 * Coarse, UX-level routing based on the auth cookies (plan §3).
 * This is NOT the security boundary: the API checks every request. Proxy only avoids
 * flashing pages a visitor can't use, so it decodes the access token without verifying it.
 */
const ACCESS_COOKIE = "cartopia_at";
const REFRESH_COOKIE = "cartopia_rt";
const PERSONA_COOKIE = "cartopia_persona";

const SIGNED_IN_ONLY = ["/account", "/seller", "/admin", "/inbox", "/notifications", "/checkout"];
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
const API_URL =
  process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** `{store}.cartopia.ng/...` renders app/(storefront)/s/[store]/... (plan §5.14). */
function storefrontProxy(request: NextRequest, store: string) {
  const { pathname, search } = request.nextUrl;
  if (pathname.startsWith("/api/v1/")) {
    return NextResponse.rewrite(new URL(`${pathname}${search}`, API_URL));
  }
  if (startsWith(pathname, MARKETPLACE_ONLY)) {
    return NextResponse.redirect(marketplaceUrl(`${pathname}${search}`));
  }
  // The internal path is never addressable directly (it could show another store on this host).
  if (startsWith(pathname, ["/s"])) {
    return NextResponse.redirect(storefrontUrl(store));
  }
  const url = request.nextUrl.clone();
  url.pathname = `/s/${store}${pathname === "/" ? "" : pathname}`;
  return NextResponse.rewrite(url);
}

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const store = storeFromHost(request.headers.get("host"));
  if (store) return storefrontProxy(request, store);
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
    const next = request.nextUrl.searchParams.get("next");
    return redirect(next?.startsWith("/") && !next.startsWith("//") ? next : "/");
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
