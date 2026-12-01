/** A test site on free hosting: one address for web and API, behind a team password. */
import { afterEach, describe, expect, it, vi } from "vitest";

import { forwardedHeaders, withGatewaySecret } from "@/lib/gateway";
import { GATE_COOKIE, gateToken, siteGate } from "@/lib/site-gate";

const PASSWORD = "team-password-for-tests";
const SITE = "https://cartopia-web.onrender.com";
const ask = (path: string, init?: RequestInit) =>
  siteGate(new Request(SITE + path, init), PASSWORD);
const submit = (password: string, next = "/") =>
  ask("/gate", { method: "POST", body: new URLSearchParams({ password, next }) });

afterEach(() => {
  vi.unstubAllEnvs();
  vi.resetModules();
});

describe("site gate", () => {
  it("is off without a password", async () => {
    expect(await siteGate(new Request(`${SITE}/`), "")).toBeNull();
  });

  it("asks for the password before any page, API call or private file", async () => {
    const page = await ask("/account?tab=1");
    expect(page?.status).toBe(401);
    expect(await page?.text()).toContain('value="/account?tab=1"');
    expect((await ask("/api/v1/products"))?.status).toBe(401);
    expect((await ask("/media/products/a.webp", { method: "POST" }))?.status).toBe(401);
    expect((await ask("/api/v1/sellers/me/documents/1/file"))?.status).toBe(401);
    expect((await ask("/", { headers: { cookie: `${GATE_COOKIE}=guess` } }))?.status).toBe(401);
  });

  it("leaves the health check, manifest and product photos open, and turns crawlers away", async () => {
    expect(await ask("/media/products/a.webp")).toBeNull();
    expect(await ask("/healthz")).toBeNull();
    expect(await ask("/manifest.webmanifest")).toBeNull();
    expect(await (await ask("/robots.txt"))?.text()).toContain("Disallow: /");
  });

  it("lets link-preview crawlers read a product, its short link and its share picture only", async () => {
    const as = (path: string, agent: string, method = "GET") =>
      ask(path, { method, headers: { "user-agent": agent } });
    const whatsapp = "WhatsApp/2.23.20 A";
    for (const path of [
      "/products/ankara-dress-87f96a",
      "/p/k7m2xq",
      "/api/v1/products/ankara-dress-87f96a/share-image",
      "/api/v1/products/short/k7m2xq",
    ]) {
      expect(await as(path, whatsapp)).toBeNull();
      expect((await as(path, "Mozilla/5.0 Chrome/120"))?.status).toBe(401);
    }
    expect((await as("/account", whatsapp))?.status).toBe(401);
    expect((await as("/api/v1/products", whatsapp))?.status).toBe(401);
    expect((await as("/products/a/b", whatsapp))?.status).toBe(401);
    expect((await as("/p/k7m2xq", whatsapp, "POST"))?.status).toBe(401);
  });

  it("lets the right password in, back to the page asked for", async () => {
    const res = await submit(PASSWORD, "/inbox");
    expect(res?.status).toBe(303);
    expect(res?.headers.get("location")).toBe(`${SITE}/inbox`);
    const cookie = res!.headers.get("set-cookie")!.split(";")[0];
    expect(cookie).toBe(`${GATE_COOKIE}=${gateToken(PASSWORD)}`);
    expect(await ask("/account", { headers: { cookie: `other=1; ${cookie}` } })).toBeNull();
  });

  it("covers store subdomains once, when there is a domain for them", async () => {
    const from = async (host: string, root: string) => {
      const body = new URLSearchParams({ password: PASSWORD });
      const request = new Request(`https://${host}/gate`, {
        method: "POST",
        body,
        headers: { host },
      });
      return (await siteGate(request, PASSWORD, root))!.headers.get("set-cookie")!;
    };
    expect(await from("mama.test.com.ng", "test.com.ng")).toContain("Domain=test.com.ng");
    expect(await from("test.com.ng", "test.com.ng")).toContain("Domain=test.com.ng");
    expect(await from("other.example", "test.com.ng")).not.toContain("Domain=");
    expect(await from("localhost:3000", "localhost:3000")).not.toContain("Domain=");
  });

  it("never sends anyone to another site, and escapes what it shows", async () => {
    const res = await submit(PASSWORD, "https://example.com/phish");
    expect(res?.headers.get("location")).toBe(`${SITE}/`);
    const page = await ask('/search?q="><script>');
    expect(await page?.text()).not.toContain("<script>");
  });

  it("stops guessing after many wrong passwords", async () => {
    let status = 0;
    for (let i = 0; i < 40 && status !== 429; i++) status = (await submit("wrong"))!.status;
    expect(status).toBe(429);
    expect((await submit(PASSWORD))?.status).toBe(429);
  });
});

describe("gateway headers", () => {
  const browser = new Headers({
    "x-forwarded-for": "102.89.1.2, 10.0.0.1",
    "x-gateway-secret": "forged",
    "x-client-ip": "1.1.1.1",
    "x-storefront-host": "forged.example",
    cookie: "a=1",
  });

  it("drops anything the browser claims", () => {
    const headers = forwardedHeaders(browser);
    expect(headers.get("x-gateway-secret")).toBeNull();
    expect(headers.get("x-client-ip")).toBeNull();
    expect(headers.get("x-storefront-host")).toBeNull();
    expect(headers.get("cookie")).toBe("a=1");
  });

  it("adds the secret and the visitor's address when configured", () => {
    vi.stubEnv("GATEWAY_SECRET", "shared");
    const headers = forwardedHeaders(browser, "shop.example");
    expect(headers.get("x-gateway-secret")).toBe("shared");
    expect(headers.get("x-client-ip")).toBe("102.89.1.2");
    expect(headers.get("x-storefront-host")).toBe("shop.example");
    expect(withGatewaySecret({ accept: "a" }).get("x-gateway-secret")).toBe("shared");
  });
});

describe("without store addresses", () => {
  it("sends store links to the marketplace", async () => {
    vi.stubEnv("NEXT_PUBLIC_STOREFRONTS", "off");
    vi.resetModules();
    const { customDomain, storefrontUrl, storeFromHost } = await import("@/lib/storefront-host");
    const root = "cartopia-web.onrender.com";
    // No address counts as a store's, even if the site's own name wasn't configured.
    expect(customDomain(root, "localhost:3000")).toBeNull();
    expect(storeFromHost(`mama.${root}`, root)).toBeNull();
    expect(storefrontUrl("mama", "/", root)).toBe(`${SITE}/search?store=mama`);
    expect(storefrontUrl("mama", "/products/x", root)).toBe(`${SITE}/products/x`);
  });
});

describe("same-origin API", () => {
  it("is relative on the server", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "same-origin");
    vi.resetModules();
    const { env, SAME_ORIGIN_API } = await import("@/lib/env");
    expect(SAME_ORIGIN_API).toBe(true);
    expect(env.apiUrl).toBe("");
  });
});
