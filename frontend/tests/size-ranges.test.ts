import { describe, expect, it } from "vitest";

import {
  combinationCount,
  emptyVariant,
  fillVariants,
  productSchema,
  regenerateVariants,
  toFormValues,
} from "@/lib/product-form";
import { addValues, expandRange, isSizeOption, numberRange, SIZE_SETS } from "@/lib/size-ranges";

describe("expandRange", () => {
  it.each([
    ["38-42", "38 39 40 41 42"],
    [" 38 – 40 ", "38 39 40"],
    ["6 to 8", "6 7 8"],
    ["6.5-8.5", "6.5 7.5 8.5"],
    ["S-XL", "S M L XL"],
    ["xs to 2xl", "XS S M L XL XXL"],
  ])("reads %s", (text, sizes) => {
    expect(expandRange(text)).toEqual(sizes.split(" "));
  });

  it.each(["42", "42-38", "40-40", "1-100", "38-42cm", "L-S", "off-white", "6-8.5", ""])(
    "leaves %j as it is",
    (text) => {
      expect(expandRange(text)).toBeNull();
    },
  );

  it("offers half sizes when asked", () => {
    expect(numberRange(38, 39, true)).toEqual(["38", "38.5", "39"]);
  });

  it("only treats size options as sizes", () => {
    expect(["Size", "Shoe size", "Sizes (EU)"].every(isSizeOption)).toBe(true);
    expect(["Colour", "Storage", "Length", "Resize"].some(isSizeOption)).toBe(false);
  });

  it("has ready-made sets", () => {
    expect(SIZE_SETS.map((s) => s.values.length)).toEqual([11, 5]);
  });

  it("adds without repeats, up to the limit", () => {
    expect(addValues(["38", "m"], ["38", "39", "M"]).values).toEqual(["38", "m", "39"]);
    const full = addValues(numberRange(1, 28)!, ["40", "41", "42"]);
    expect(full.values).toHaveLength(30);
    expect(full.dropped).toBe(1);
  });
});

describe("variants from many sizes", () => {
  const options = [
    { name: "Size", values: expandRange("38-42")! },
    { name: "Colour", values: ["Black", "Brown", "Tan"] },
  ];
  const rows = regenerateVariants(options, [emptyVariant({}, 1_500_000)]);

  it("makes every combination", () => {
    expect(combinationCount(options)).toBe(15);
    expect(rows).toHaveLength(15);
  });

  it("fills all of them, or one size or colour, leaving the rest", () => {
    const all = fillVariants(rows, { price: 2_000_000, stock_quantity: "4" });
    expect(all.every((r) => r.price === 2_000_000 && r.stock_quantity === "4")).toBe(true);
    const tan = fillVariants(all, { price: 2_500_000 }, { option: "Colour", value: "Tan" });
    expect(tan.filter((r) => r.price === 2_500_000)).toHaveLength(5);
    expect(tan.every((r) => r.stock_quantity === "4")).toBe(true);
    const off = fillVariants(tan, { is_active: false }, { option: "Size", value: "42" });
    expect(off.filter((r) => !r.is_active)).toHaveLength(3);
  });

  it("refuses to save more combinations than the limit instead of dropping some", () => {
    const many = [
      { name: "Size", values: SIZE_SETS[0].values },
      { name: "Colour", values: numberRange(1, 10)! },
    ];
    const result = productSchema.safeParse({
      ...toFormValues(),
      title: "Leather sandals",
      category_id: "x",
      options: many,
      variants: regenerateVariants(many, [emptyVariant({}, 100)]),
    });
    expect(result.success).toBe(false);
    expect(result.error?.issues.some((i) => i.path[0] === "options")).toBe(true);
  });
});
