import { describe, expect, it } from "vitest";

import {
  customDomain,
  isStorefrontHost,
  marketplaceUrl,
  storeFromHost,
  storefrontUrl,
  storeUrl,
} from "@/lib/storefront-host";

describe("storeFromHost", () => {
  it.each([
    ["mama-nkechi.localhost:3000", "localhost:3000", "mama-nkechi"],
    ["Mama-Nkechi.Cartopia.NG", "cartopia.ng", "mama-nkechi"],
  ])("reads the store from %s", (host, root, slug) => {
    expect(storeFromHost(host, root)).toBe(slug);
  });

  it.each([
    "localhost:3000",
    "cartopia.ng",
    "www.cartopia.ng",
    "api.cartopia.ng",
    "a.b.cartopia.ng",
    "cartopia.ng.evil.com",
    "evilcartopia.ng",
    "-bad.cartopia.ng",
    "",
  ])("treats %j as not a store", (host) => {
    expect(storeFromHost(host, "cartopia.ng")).toBeNull();
  });

  it("builds URLs with the right scheme", () => {
    expect(storefrontUrl("ada", "/about", "localhost:3000")).toBe(
      "http://ada.localhost:3000/about",
    );
    expect(storefrontUrl("ada", "/", "cartopia.ng")).toBe("https://ada.cartopia.ng/");
    expect(marketplaceUrl("/login", "cartopia.ng")).toBe("https://cartopia.ng/login");
  });
});

describe("customDomain", () => {
  it.each([
    ["shop.mamankechi.com", "shop.mamankechi.com"],
    ["MamaNkechi.com:443", "mamankechi.com"],
    ["mamankechi.com.", "mamankechi.com"],
    ["cartopia.ng.evil.com", "cartopia.ng.evil.com"],
  ])("recognises %s as a seller's own domain", (host, name) => {
    expect(customDomain(host, "cartopia.ng")).toBe(name);
  });

  it.each([
    "cartopia.ng",
    "cartopia.ng.",
    "ada.cartopia.ng",
    "a.b.cartopia.ng:443",
    "localhost:3000",
    "ada.localhost:3000",
    "web:3000",
    "192.168.1.20:3000",
    "[::1]:3000",
    "",
  ])("leaves %j to the marketplace and subdomains", (host) => {
    expect(customDomain(host, "cartopia.ng")).toBeNull();
  });

  it("covers both kinds of store address", () => {
    expect(isStorefrontHost("ada.cartopia.ng", "cartopia.ng")).toBe(true);
    expect(isStorefrontHost("shop.ada.com", "cartopia.ng")).toBe(true);
    expect(isStorefrontHost("cartopia.ng", "cartopia.ng")).toBe(false);
  });

  it("prefers the store's own domain in links, keeping the local port", () => {
    expect(storeUrl({ slug: "ada", domain: "shop.ada.com" }, "/about", "cartopia.ng")).toBe(
      "https://shop.ada.com/about",
    );
    expect(storeUrl({ slug: "ada", domain: "shop.ada.test" }, "/", "localhost:3000")).toBe(
      "http://shop.ada.test:3000/",
    );
    expect(storeUrl({ slug: "ada", domain: null }, "/", "cartopia.ng")).toBe(
      "https://ada.cartopia.ng/",
    );
  });
});
