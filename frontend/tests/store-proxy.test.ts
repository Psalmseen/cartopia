/** What a store's own address handles itself, and what it hands over to the marketplace. */
import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

beforeEach(() => {
  vi.stubEnv("NEXT_PUBLIC_ROOT_DOMAIN", "cartopia.com.ng");
  vi.stubEnv("NEXT_PUBLIC_API_URL", "same-origin");
  vi.stubEnv("API_INTERNAL_URL", "https://api.example.test");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
  vi.resetModules();
});

async function visit(host: string, path: string) {
  const { proxy } = await import("@/proxy");
  const res = await proxy(new NextRequest(`https://${host}${path}`, { headers: { host } }));
  return {
    status: res.status,
    redirect: res.headers.get("location"),
    rewrite: res.headers.get("x-middleware-rewrite"),
  };
}

describe("a store's own subdomain", () => {
  const host = "lizzies-shoes.cartopia.com.ng";

  it.each([
    "/login",
    "/register",
    "/forgot-password",
    "/reset-password",
    "/cart",
    "/cart/add",
    "/checkout",
    "/checkout/success",
    "/checkout/quote/abc",
    "/account",
    "/account/orders",
    "/account/orders/abc",
    "/account/returns/new",
    "/account/disputes/abc",
    "/account/addresses",
    "/inbox",
    "/inbox/new",
    "/inbox/abc",
    "/notifications",
  ])("shows %s inside the store", async (path) => {
    const r = await visit(host, `${path}?next=%2F`);
    expect(r.redirect).toBeNull();
    expect(r.rewrite).toContain(`/s/lizzies-shoes${path}`);
  });

  it.each(["/account/settings", "/seller", "/admin", "/sell"])(
    "still hands %s to the marketplace",
    async (path) => {
      const r = await visit(host, path);
      expect(r.redirect).toBe(`https://cartopia.com.ng${path}`);
    },
  );

  it("keeps ordinary store pages where they are", async () => {
    expect((await visit(host, "/products/quality-heels")).rewrite).toContain(
      "/s/lizzies-shoes/products/quality-heels",
    );
  });
});

describe("a seller's own domain", () => {
  it("cannot share Cartopia's sign-in, so it still goes to the marketplace", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ slug: "lizzies-shoes", redirect: false })),
    );
    for (const path of ["/login", "/cart", "/checkout", "/account/orders"]) {
      const r = await visit("shop.lizzieshoes.com", path);
      expect(r.redirect).toBe(`https://cartopia.com.ng${path}`);
    }
  });
});
