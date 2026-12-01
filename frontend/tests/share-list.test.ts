import { describe, expect, it } from "vitest";

import { MAX_LISTED, shareListText } from "@/lib/share";

const item = (n: number, prices: number[]) => ({
  slug: `item-${n}`,
  short_code: `code${String(n).padStart(2, "0")}`,
  title: `Item ${n}`,
  variants: prices.map((price) => ({ price })),
});

describe("shareListText", () => {
  it("lists each product with its price and short link", () => {
    expect(shareListText([item(1, [1_850_000]), item(2, [500_000, 900_000])])).toBe(
      "Item 1 · ₦18,500\nhttp://localhost:3000/p/code01\n\nItem 2 · from ₦5,000\nhttp://localhost:3000/p/code02",
    );
  });

  it("leaves out the price when nothing is on sale, and counts only active variants", () => {
    const off = { ...item(3, []), variants: [{ price: 100, is_active: false }] };
    expect(shareListText([off])).toBe("Item 3\nhttp://localhost:3000/p/code03");
    const mixed = {
      ...item(4, []),
      variants: [{ price: 900_000, is_active: false }, { price: 400_000 }],
    };
    expect(shareListText([mixed])).toContain("Item 4 · ₦4,000");
  });

  it("stops at the limit", () => {
    const many = Array.from({ length: MAX_LISTED + 5 }, (_, i) => item(i, [100_000]));
    expect(shareListText(many).split("\n\n")).toHaveLength(MAX_LISTED);
  });
});
