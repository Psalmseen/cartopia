import { describe, expect, it } from "vitest";

import { buildTheme, contrast, MIN_CONTRAST, textOn, themeCss, type Brand } from "@/lib/theme";

const brand = (over: Partial<Brand> = {}): Brand => ({
  primary: "#0d6e4f",
  accent: "#f59e0b",
  font: "geist",
  corners: "rounded",
  mode: "auto",
  ...over,
});

// Deliberately awkward brand colours: very light, very dark, mid-grey, saturated.
const COLOURS = [
  "#ffffff", "#000000", "#ffe100", "#f9a8d4", "#777777", "#7f7f7f",
  "#ff0000", "#00ff00", "#0000ff", "#101828", "#8b1e5b", "#22d3ee",
]; // prettier-ignore

describe("storefront theme contrast guard", () => {
  it.each(COLOURS.flatMap((p) => ["#ffe100", "#111111", "#808080"].map((a) => [p, a])))(
    "primary %s with accent %s stays readable in both modes",
    (primary, accent) => {
      const theme = buildTheme(brand({ primary, accent }));
      for (const t of [theme.light, theme.dark]) {
        const pairs: [string, string][] = [
          [t.primary, t.surface], // links
          [t.primary, t["surface-muted"]],
          [t["primary-foreground"], t.primary], // buttons
          [t["primary-foreground"], t["primary-hover"]],
          [t["primary-soft-foreground"], t["primary-soft"]],
          [t["accent-foreground"], t.accent],
          [t["accent-soft-foreground"], t["accent-soft"]],
          [t.foreground, t.background],
        ];
        for (const [fg, bg] of pairs) {
          expect(contrast(fg, bg), `${fg} on ${bg}`).toBeGreaterThanOrEqual(MIN_CONTRAST);
        }
      }
    },
  );

  it("keeps a readable colour exactly as chosen", () => {
    const theme = buildTheme(brand({ primary: "#8b1e5b", mode: "light" }));
    expect(theme.light.primary).toBe("#8b1e5b");
    expect(theme.warnings).toEqual([]);
  });

  it("warns only about the modes the store actually uses", () => {
    const pale = buildTheme(brand({ primary: "#ffe100", mode: "light" }));
    expect(pale.warnings.map((w) => w.mode)).toEqual(["light"]);
    const deep = buildTheme(brand({ primary: "#101828", mode: "auto" }));
    expect(deep.warnings.map((w) => w.mode)).toEqual(["dark"]);
  });

  it("picks black or white text", () => {
    expect(textOn("#ffe100")).toBe("#000000");
    expect(textOn("#101828")).toBe("#ffffff");
  });

  it("never lets an invalid colour into the stylesheet", () => {
    const css = themeCss(brand({ primary: "red;}</style><script>", accent: "url(x)" }));
    expect(css).not.toContain("<");
    expect(css).not.toContain("url(");
    expect(css).toContain(".store-theme{--radius:0.75rem;");
  });
});
