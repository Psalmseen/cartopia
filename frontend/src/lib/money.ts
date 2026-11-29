/** All amounts are integer kobo (₦1 = 100 kobo), matching the API (plan §4). */

const ngn = new Intl.NumberFormat("en-NG", {
  style: "currency",
  currency: "NGN",
  maximumFractionDigits: 2,
  minimumFractionDigits: 0,
});

export function formatNaira(kobo: number | null | undefined): string {
  if (kobo == null) return "—";
  return ngn.format(kobo / 100);
}

export function formatNairaRange(minKobo: number, maxKobo: number): string {
  return minKobo === maxKobo
    ? formatNaira(minKobo)
    : `${formatNaira(minKobo)} – ${formatNaira(maxKobo)}`;
}

/** "12,500" / "₦12,500.50" → 1250050. Returns null for empty or invalid input. */
export function parseNaira(input: string): number | null {
  const cleaned = input.replace(/[₦,\s]/g, "");
  if (!cleaned) return null;
  if (!/^\d+(\.\d{0,2})?$/.test(cleaned)) return null;
  return Math.round(Number(cleaned) * 100);
}

/** 1250050 → "12,500.50" for editing in an input. */
export function nairaInputValue(kobo: number | null | undefined): string {
  if (kobo == null) return "";
  const naira = kobo / 100;
  return naira.toLocaleString("en-NG", { maximumFractionDigits: 2 });
}
