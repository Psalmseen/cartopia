/**
 * Storefront theming (plan §5.14): a seller's brand becomes design-token overrides, with an
 * accessibility guard so text always meets WCAG AA contrast, whatever colours they pick.
 * Pure functions: used by the server-rendered storefront, its manifest and the live editor.
 */
export type Brand = {
  primary: string;
  accent: string;
  font: string;
  corners: "sharp" | "rounded" | "pill";
  mode: "auto" | "light" | "dark";
};

export const MIN_CONTRAST = 4.5;
const HEX = /^#[0-9a-f]{6}$/i;
const FALLBACK = { primary: "#0d6e4f", accent: "#f59e0b" };

// Neutral surfaces, so no marketplace green tints a seller's brand.
const NEUTRALS = {
  light: {
    background: "#f8f8f8",
    surface: "#ffffff",
    "surface-muted": "#f1f2f3",
    foreground: "#141517",
    "muted-foreground": "#5c6066",
    border: "#e4e6e8",
    input: "#d0d3d7",
  },
  dark: {
    background: "#0e0f11",
    surface: "#16181b",
    "surface-muted": "#1f2226",
    foreground: "#eceef0",
    "muted-foreground": "#a1a7ae",
    border: "#2a2e33",
    input: "#3a3f46",
  },
};
const RADIUS = { sharp: "0.125rem", rounded: "0.75rem", pill: "1.5rem" };

function channels(hex: string): [number, number, number] {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function luminance(hex: string): number {
  const [r, g, b] = channels(hex).map((c) => {
    const s = c / 255;
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** `amount` of `other` blended into `color` (0 = color, 1 = other). */
export function mix(color: string, other: string, amount: number): string {
  const a = channels(color);
  const b = channels(other);
  const out = a.map((c, i) => Math.round(c + (b[i] - c) * amount));
  return `#${out.map((c) => c.toString(16).padStart(2, "0")).join("")}`;
}

/** White or black, whichever reads better. One of them always reaches 4.5:1. */
export const textOn = (background: string) =>
  contrast(background, "#ffffff") >= contrast(background, "#000000") ? "#ffffff" : "#000000";

/** Darken (on light) or lighten (on dark) `color` just enough to be readable on `against`. */
export function readableOn(color: string, against: string, min = MIN_CONTRAST): string {
  const towards = luminance(against) > 0.4 ? "#000000" : "#ffffff";
  for (let step = 0; step <= 100; step += 2) {
    const candidate = mix(color, towards, step / 100);
    if (contrast(candidate, against) >= min) return candidate;
  }
  return towards;
}

function modeTokens(brandPrimary: string, brandAccent: string, mode: "light" | "dark") {
  const n = NEUTRALS[mode];
  // The least forgiving surface text can sit on in this mode.
  const primary = readableOn(brandPrimary, n["surface-muted"]);
  const primarySoft = mix(brandPrimary, n.surface, mode === "light" ? 0.9 : 0.82);
  const accentSoft = mix(brandAccent, n.surface, mode === "light" ? 0.82 : 0.84);
  return {
    ...n,
    primary,
    "primary-foreground": textOn(primary),
    "primary-hover": mix(primary, mode === "light" ? "#000000" : "#ffffff", 0.14),
    "primary-soft": primarySoft,
    "primary-soft-foreground": readableOn(primary, primarySoft),
    ring: primary,
    accent: brandAccent,
    "accent-foreground": textOn(brandAccent),
    "accent-soft": accentSoft,
    "accent-soft-foreground": readableOn(brandAccent, accentSoft),
  };
}

export type ThemeWarning = { mode: "light" | "dark"; from: string; to: string };

export function buildTheme(brand: Brand) {
  // The API validates colours; re-check here so nothing unexpected reaches a <style> tag.
  const primary = HEX.test(brand.primary) ? brand.primary.toLowerCase() : FALLBACK.primary;
  const accent = HEX.test(brand.accent) ? brand.accent.toLowerCase() : FALLBACK.accent;
  const light = modeTokens(primary, accent, "light");
  const dark = modeTokens(primary, accent, "dark");
  const warnings: ThemeWarning[] = [];
  const used = brand.mode === "auto" ? (["light", "dark"] as const) : [brand.mode];
  for (const mode of used) {
    const to = mode === "light" ? light.primary : dark.primary;
    if (to !== primary) warnings.push({ mode, from: primary, to });
  }
  return { light, dark, radius: RADIUS[brand.corners] ?? RADIUS.rounded, warnings };
}

const declarations = (tokens: Record<string, string>) =>
  Object.entries(tokens)
    .map(([name, value]) => `--${name}:${value};`)
    .join("");

/** CSS scoped to `.store-theme`; light, forced dark, and follow-the-device. */
export function themeCss(brand: Brand): string {
  const { light, dark, radius } = buildTheme(brand);
  return [
    `.store-theme{--radius:${radius};${declarations(light)}}`,
    `.store-theme[data-theme="dark"]{${declarations(dark)}}`,
    `@media (prefers-color-scheme:dark){.store-theme[data-theme="auto"]{${declarations(dark)}}}`,
  ].join("\n");
}
