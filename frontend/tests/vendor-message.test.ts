import { describe, expect, it } from "vitest";

import { readVendorMessage } from "@/lib/vendor-message";

describe("readVendorMessage", () => {
  it("reads a typical shoe post", () => {
    const got = readVendorMessage(
      "🔥🔥 *NEW ARRIVAL* 🔥🔥\n*Italian leather loafers*\nPrice: ₦18,500\nSize: 38-45\nColour: black, coffee brown\nDM to order 08031234567",
    );
    expect(got).toMatchObject({
      name: "Italian leather loafers",
      price: 1_850_000,
      severalPrices: false,
      sizes: ["38", "39", "40", "41", "42", "43", "44", "45"],
      colours: ["Black", "Coffee Brown"],
    });
  });

  it.each([
    ["Crocs 15k", 1_500_000],
    ["Crocs 7.5k each", 750_000],
    ["Crocs #12,000", 1_200_000],
    ["Crocs N9500", 950_000],
    ["Crocs NGN 25,000", 2_500_000],
    ["Crocs 4500 naira", 450_000],
    ["Crocs. Price - 6000", 600_000],
  ])("finds the price in %j", (text, kobo) => {
    expect(readVendorMessage(text).price).toBe(kobo);
  });

  it("prefers the retail price and says there are several", () => {
    const got = readVendorMessage("Wrap gown\nWholesale: 6k\nRetail: 8,500 naira");
    expect(got).toMatchObject({ name: "Wrap gown", price: 850_000, severalPrices: true });
  });

  it("never mistakes phone or account numbers for a price or a size", () => {
    const got = readVendorMessage(
      "Quality handbag\nCall 0803 123 4567 or +2348051234567\nAcct 0123456789 GTB",
    );
    expect(got.price).toBeUndefined();
    expect(got.sizes).toEqual([]);
  });

  it.each([
    ["Gown\nSizes S - XXL", "S M L XL XXL"],
    ["Sneakers size 40, 41 and 43", "40 41 43"],
    ["Sandals\n39 to 41\n12k", "39 40 41"],
    ["Tops\nSize: M L XL", "M L XL"],
    ["Shoes available in sizes 6-8 and 10", "6 7 8 10"],
  ])("finds the sizes in %j", (text, sizes) => {
    expect(readVendorMessage(text).sizes).toEqual(sizes.split(" "));
  });

  it("finds colours named in passing, longest names first", () => {
    const got = readVendorMessage("Army green and royal blue joggers, also in white. 9k");
    expect(got.colours).toEqual(["Army Green", "Royal Blue", "White"]);
  });

  it("copes with a message that says very little", () => {
    expect(readVendorMessage("👍")).toEqual({
      name: undefined,
      price: undefined,
      severalPrices: false,
      sizes: [],
      colours: [],
    });
  });

  it("keeps contact details out of the name", () => {
    expect(readVendorMessage("Ankara fabric wa.me/2348031234567 08031234567").name).toBe(
      "Ankara fabric",
    );
  });
});
