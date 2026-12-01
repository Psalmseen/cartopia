import { describe, expect, it } from "vitest";

import { draftFor, EMPTY_SHARED, mergeUp, split, type Batch, type Shared } from "@/lib/quick-add";

const shared: Shared = {
  ...EMPTY_SHARED,
  name: "Italian loafers",
  category_id: "shoes",
  price: 1_800_000,
  stock: "3",
  sizes: ["40", "41"],
  colours: ["Black", "Tan"],
};
const own = { name: "", price: null };

describe("draftFor", () => {
  it("builds every size and colour at the shared price and stock", () => {
    const draft = draftFor(shared, own);
    if (!("body" in draft)) throw new Error(draft.problem);
    expect(draft.body.title).toBe("Italian loafers");
    expect(draft.body.options!.map((o) => o.name)).toEqual(["Size", "Colour"]);
    expect(draft.body.variants).toHaveLength(4);
    expect(draft.body.variants.every((v) => v.price === 1_800_000 && v.stock_quantity === 3)).toBe(
      true,
    );
    expect(draft.body.description).toBe(
      "Italian loafers. Sizes: 40, 41. Colours: Black, Tan. Message me in the chat if you have any questions.",
    );
  });

  it("lets one item have its own name and price", () => {
    const draft = draftFor(shared, { name: "Suede loafers", price: 2_100_000 });
    if (!("body" in draft)) throw new Error(draft.problem);
    expect([draft.body.title, draft.body.variants[0].price]).toEqual(["Suede loafers", 2_100_000]);
  });

  it("makes a single variant without sizes or colours, and no stock for a pre-order", () => {
    const draft = draftFor(
      { ...shared, sizes: [], colours: [], fulfilment_type: "on_request", lead_time_days: "5" },
      own,
    );
    if (!("body" in draft)) throw new Error(draft.problem);
    expect(draft.body.variants).toHaveLength(1);
    expect(draft.body.variants[0].stock_quantity).toBeNull();
    expect(draft.body.lead_time_days).toBe(5);
  });

  it.each([
    [{ category_id: "" }, "category"],
    [{ name: "" }, "name"],
    [{ price: null }, "price"],
    [{ stock: "" }, "how many"],
    [{ fulfilment_type: "on_request" as const }, "days"],
    [
      { sizes: Array.from({ length: 30 }, (_, i) => String(i)), colours: ["a", "b", "c", "d"] },
      "limit",
    ],
  ])("says what's missing: %j", (change, word) => {
    const draft = draftFor({ ...shared, ...change }, own);
    expect("problem" in draft && draft.problem.toLowerCase()).toContain(word);
  });
});

describe("grouping photos", () => {
  const batch: Batch<string> = [
    { id: 1, name: "A", price: null, photos: ["a"] },
    { id: 2, name: "", price: null, photos: ["b"] },
    { id: 3, name: "C", price: 5, photos: ["c"] },
  ];

  it("joins an item to the one above, keeping that one's details", () => {
    expect(mergeUp(batch, 2).map((i) => [i.name, i.photos.join()])).toEqual([
      ["A", "a,b"],
      ["C", "c"],
    ]);
    expect(mergeUp(batch, 1)).toBe(batch);
  });

  it("stops at ten photos each", () => {
    const full: Batch<string> = [{ ...batch[0], photos: Array(10).fill("x") }, batch[1]];
    expect(mergeUp(full, 2)).toBe(full);
  });

  it("separates them again", () => {
    let id = 10;
    const parts = split(mergeUp(batch, 2), 1, () => ++id);
    expect(parts.map((i) => [i.id, i.photos.join()])).toEqual([
      [1, "a"],
      [11, "b"],
      [3, "c"],
    ]);
  });
});
