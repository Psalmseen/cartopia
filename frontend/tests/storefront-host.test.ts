import { describe, expect, it } from "vitest";

import { marketplaceUrl, storeFromHost, storefrontUrl } from "@/lib/storefront-host";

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
