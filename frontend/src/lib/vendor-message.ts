/** Reads the price, sizes, colours and a name out of a vendor's WhatsApp message. A starting
 *  point the seller checks: nothing from the message is published as written. */
import { addValues, expandRange, numberRange } from "@/lib/size-ranges";

export type VendorDetails = {
  name?: string;
  /** Kobo. */
  price?: number;
  /** The message names more than one price: the seller should check which was picked. */
  severalPrices: boolean;
  sizes: string[];
  colours: string[];
};

const PHONE = /(?:\+?234|\b0)[\s-]?[789][01](?:[\s-]?\d){8}/g;
const LINK = /\b(?:https?:\/\/|www\.|wa\.me\/)\S+/gi;

const AMOUNT = String.raw`(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)`;
const PRICE_PATTERNS = [
  // ₦15,000 · N15000 · NGN 15k · #15,000
  new RegExp(String.raw`(?:₦|#|\bNGN|(?<![a-z])N(?=\s?\d))\s?${AMOUNT}\s?(k\b)?`, "gi"),
  new RegExp(String.raw`(?<![\d.,])${AMOUNT}\s?(k)\b`, "gi"),
  new RegExp(String.raw`(?<![\d.,])${AMOUNT}\s?()naira\b`, "gi"),
  new RegExp(String.raw`\bprice\b[^\d\n]{0,12}?${AMOUNT}\s?(k\b)?`, "gi"),
];

const COLOURS = [
  "army green", "royal blue", "sky blue", "navy blue", "rose gold", "multicolour", "multicolor",
  "black", "white", "red", "blue", "green", "brown", "tan", "wine", "pink", "purple", "yellow",
  "orange", "grey", "gray", "gold", "silver", "cream", "beige", "navy", "nude", "burgundy",
  "coffee", "ash", "lilac", "peach", "teal", "maroon", "khaki",
]; // prettier-ignore

/** Lines that sell or give instructions rather than say what the item is. */
const NOT_A_NAME =
  /^(new( arrivals?| stock)?|available( now)?|in stock|restocked?|price|sizes?|colou?rs?|dm|order|pay(ment)?|delivery|call|contact|whatsapp|send|kindly|hello|hi|good (morning|afternoon|evening))\b/i;

const titleCase = (text: string) => text.replace(/\b[a-z]/g, (c) => c.toUpperCase());

function prices(text: string) {
  const found: { naira: number; at: number }[] = [];
  for (const pattern of PRICE_PATTERNS) {
    for (const match of text.matchAll(pattern)) {
      const naira = Number(match[1].replace(/,/g, "")) * (match[2] ? 1000 : 1);
      const at = match.index + match[0].indexOf(match[1]);
      if (naira >= 100 && naira <= 100_000_000 && !found.some((f) => f.at === at)) {
        found.push({ naira, at });
      }
    }
  }
  return found.sort((a, b) => a.at - b.at);
}

/** The selling price: the one on a retail or "price" line if there is one, else the first. */
function pickPrice(text: string) {
  const all = prices(text);
  const line = (at: number) =>
    text.slice(text.lastIndexOf("\n", at) + 1, (text + "\n").indexOf("\n", at));
  const chosen =
    all.find((p) => /retail/i.test(line(p.at))) ??
    all.find((p) => /\bprice\b/i.test(line(p.at)) && !/whole\s?sale/i.test(line(p.at))) ??
    all.find((p) => !/whole\s?sale/i.test(line(p.at))) ??
    all[0];
  return {
    price: chosen ? Math.round(chosen.naira * 100) : undefined,
    severalPrices: new Set(all.map((p) => p.naira)).size > 1,
  };
}

// A size is a short number that isn't part of a longer one such as "15,000" or "7.5k".
const BEFORE = String.raw`(?<!\d|\d[,.])`;
const AFTER = String.raw`(?!\d|[,.]\d|k)`;
const SIZE_RANGE = new RegExp(
  String.raw`${BEFORE}(\d{1,2}(?:\.5)?)\s*(?:-|–|—|\bto\b)\s*(\d{1,2}(?:\.5)?)${AFTER}`,
  "gi",
);
const ONE_SIZE = new RegExp(String.raw`${BEFORE}(?:[1-9]|[1-5]\d)(?:\.5)?${AFTER}`, "gi");
const LETTER_RANGE =
  /\b(2XL|XXXL|XXL|XL|XS|S|M|L)\s*(?:-|–|—|\bto\b)\s*(2XL|3XL|XXXL|XXL|XL|M|L|S)\b/gi;

function sizesIn(line: string): string[] {
  let found: string[] = [];
  const add = (more: string[]) => (found = addValues(found, more).values);
  let rest = line.replace(LETTER_RANGE, (whole) => {
    add(expandRange(whole) ?? []);
    return " ";
  });
  rest = rest.replace(SIZE_RANGE, (_, from, to) => {
    add(numberRange(Number(from), Number(to)) ?? []);
    return " ";
  });
  add(rest.match(ONE_SIZE) ?? []);
  // Single letters only count in capitals, so the "s" in "it's" isn't a size.
  add(rest.match(/\b(?:XXXL|XXL|XL|XS|[SML]|[23]XL)\b/g) ?? []);
  return found;
}

function sizes(lines: string[]): string[] {
  const labelled = lines.filter((l) => /\bsizes?\b/i.test(l));
  if (labelled.length) {
    return labelled.reduce<string[]>(
      (all, line) =>
        addValues(all, sizesIn(line.slice(line.search(/\bsizes?\b/i)).replace(/\bsizes?\b/i, "")))
          .values,
      [],
    );
  }
  // A line that is only a range: "38-45" (shoes, clothes) or "S - XXL".
  for (const line of lines) {
    const alone = expandRange(line);
    if (alone && (!/^\d/.test(alone[0]) || (Number(alone[0]) >= 18 && alone.length <= 20))) {
      return alone;
    }
  }
  return [];
}

function colours(lines: string[]): string[] {
  let found: string[] = [];
  const add = (more: string[]) => (found = addValues(found, more.map(titleCase)).values);
  const labelled = lines.map((l) => /\bcolou?rs?\b\s*(?:available)?\s*[:=-]\s*(.+)$/i.exec(l)?.[1]);
  for (const list of labelled) {
    if (!list) continue;
    add(
      list
        .split(/,|\/|&|\||\band\b/i)
        .map((v) =>
          v
            .replace(/[.!]+$/, "")
            .trim()
            .toLowerCase(),
        )
        .filter((v) => v.length >= 3 && v.length <= 30 && !/\d/.test(v)),
    );
  }
  if (found.length) return found;
  let text = lines.join("\n").toLowerCase();
  const seen: { colour: string; at: number }[] = [];
  for (const colour of COLOURS) {
    // Longest names come first, and are blanked so "army green" doesn't also give "green".
    text = text.replace(new RegExp(`\\b${colour}\\b`, "g"), (match, at: number) => {
      seen.push({ colour, at });
      return " ".repeat(match.length);
    });
  }
  add(seen.sort((a, b) => a.at - b.at).map((s) => s.colour));
  return found;
}

function name(lines: string[]): string | undefined {
  for (const line of lines) {
    if (NOT_A_NAME.test(line)) continue;
    let text = line;
    for (const pattern of PRICE_PATTERNS) text = text.replace(pattern, " ");
    text = text
      .replace(/\b(price|sizes?|colou?rs?|available|only|each|per piece)\b.*$/i, " ")
      .replace(/(?:₦|#|@\S+)/g, " ")
      .replace(/\s+/g, " ")
      .replace(/^[\s\-–:|,.!]+|[\s\-–:|,.!@]+$/g, "");
    if ((text.match(/\p{L}/gu)?.length ?? 0) >= 3) return text.slice(0, 80).trim();
  }
  return undefined;
}

export function readVendorMessage(message: string): VendorDetails {
  const text = message
    .replace(/[\p{Extended_Pictographic}\u{FE0F}\u{200D}]/gu, " ")
    .replace(/[*_~`]/g, "") // WhatsApp's bold, italic and strikethrough marks
    .replace(LINK, " ") // before phone numbers: a chat link contains one
    .replace(PHONE, " ");
  const lines = text
    .split(/\r?\n/)
    .map((l) => l.replace(/\s+/g, " ").trim())
    .filter(Boolean);
  const joined = lines.join("\n");
  return {
    name: name(lines),
    ...pickPrice(joined),
    sizes: sizes(lines),
    colours: colours(lines),
  };
}
