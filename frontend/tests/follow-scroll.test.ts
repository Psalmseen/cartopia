import { describe, expect, it } from "vitest";

import { followsNewest } from "@/lib/follow-scroll";

const at = (scrollTop: number, scrollHeight = 1000) => ({
  scrollTop,
  scrollHeight,
  clientHeight: 400,
});

describe("followsNewest", () => {
  it("follows while the reader is at or near the end", () => {
    expect(followsNewest(at(600), 600, false)).toBe(true);
    expect(followsNewest(at(550), 600, true)).toBe(true);
  });

  it("keeps following when content arrives below before the scroll event", () => {
    expect(followsNewest(at(600, 1300), 600, true)).toBe(true);
  });

  it("stops when the reader moves up", () => {
    expect(followsNewest(at(200), 600, true)).toBe(false);
  });

  it("stays stopped until the reader is back at the end", () => {
    expect(followsNewest(at(300), 200, false)).toBe(false);
    expect(followsNewest(at(590), 300, false)).toBe(true);
  });
});
