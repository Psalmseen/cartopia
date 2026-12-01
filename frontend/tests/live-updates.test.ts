import { describe, expect, it } from "vitest";

import { changedBy } from "@/lib/live-updates";

describe("changedBy", () => {
  it.each([
    ["/account/disputes/abc", "disputes"],
    ["/seller/disputes/abc", "disputes"],
    ["/account/returns/abc", "returns"],
    ["/seller/returns/abc", "returns"],
    ["/seller/orders/abc", "orders"],
    ["/seller/payouts", "seller"],
  ])("refreshes what %s is about", (url, key) => {
    expect(changedBy(url)[0][0]).toBe(key);
  });

  it("leaves everything alone for other pages", () => {
    expect(changedBy("/account")).toEqual([]);
    expect(changedBy("/account/returnsandmore")).toEqual([]);
  });
});
