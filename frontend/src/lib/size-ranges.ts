/** Listing many sizes at once: "38-42" or "S-XXL" instead of typing each one. */

/** The API's limit on values per option. */
export const MAX_VALUES = 30;

const LETTERS = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL"];
const SAME_AS: Record<string, string> = { "2XS": "XXS", "2XL": "XXL", "3XL": "XXXL" };
const BETWEEN = String.raw`\s*(?:-|–|—|\bto\b)\s*`;
const NUMBERS = new RegExp(String.raw`^\s*(\d{1,3}(?:\.5)?)${BETWEEN}(\d{1,3}(?:\.5)?)\s*$`, "i");
const SIZE_WORD = "(2XS|XXS|XS|S|M|L|XL|XXL|2XL|XXXL|3XL)";
const WORDS = new RegExp(`^\\s*${SIZE_WORD}${BETWEEN}${SIZE_WORD}\\s*$`, "i");

/** Ranges are only expanded for options about size: elsewhere "10-12" may be meant as written. */
export const isSizeOption = (name: string) => /\bsizes?\b/i.test(name);

/** Every size from one number to another, or null if that isn't a sensible range. */
export function numberRange(from: number, to: number, halves = false): string[] | null {
  const step = halves ? 0.5 : 1;
  const count = (to - from) / step + 1;
  const whole = Number.isInteger(count) && Number.isInteger(from * 2) && Number.isInteger(to * 2);
  if (!whole || from <= 0 || count < 2 || count > MAX_VALUES) return null;
  return Array.from({ length: count }, (_, i) => String(from + i * step));
}

/** "38-42" → 38…42; "S to XL" → S, M, L, XL; anything else → null. */
export function expandRange(text: string): string[] | null {
  const numbers = NUMBERS.exec(text);
  if (numbers) return numberRange(Number(numbers[1]), Number(numbers[2]));
  const words = WORDS.exec(text);
  if (!words) return null;
  const [from, to] = [words[1], words[2]].map((word) => {
    const upper = word.toUpperCase();
    return LETTERS.indexOf(SAME_AS[upper] ?? upper);
  });
  return from < to ? LETTERS.slice(from, to + 1) : null;
}

export const SIZE_SETS = [
  { label: "Shoes 36–46", values: numberRange(36, 46)! },
  { label: "Clothing S–XXL", values: expandRange("S-XXL")! },
];

/** Adds sizes, skipping ones already listed, up to the limit. `dropped`: how many didn't fit. */
export function addValues(current: string[], added: string[]) {
  const have = new Set(current.map((v) => v.toLowerCase()));
  const fresh = added.filter((v) => !have.has(v.toLowerCase()));
  const room = Math.max(0, MAX_VALUES - current.length);
  return {
    values: [...current, ...fresh.slice(0, room)],
    dropped: Math.max(0, fresh.length - room),
  };
}
