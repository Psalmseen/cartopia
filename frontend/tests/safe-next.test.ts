import { describe, expect, it } from "vitest";

import { safeNext } from "@/lib/safe-next";

describe("safeNext", () => {
  it("keeps paths on this site", () => {
    for (const path of ["/", "/account", "/search?q=a%2F%2Fb#top", "/inbox/1?x=//y"]) {
      expect(safeNext(path)).toBe(path);
    }
  });

  it("refuses anything that could leave the site", () => {
    for (const path of [
      null,
      "",
      "account",
      "https://evil.example",
      "javascript:alert(1)",
      "//evil.example",
      "/\\evil.example",
      "/\t/evil.example",
      "/\n/evil.example",
      "\\\\evil.example",
    ]) {
      expect(safeNext(path, "/home")).toBe("/home");
    }
  });
});
