/** Sharing a product: its picture, its short link and the words that go with them. */
import { env } from "@/lib/env";
import { formatNaira } from "@/lib/money";
import { marketplaceUrl } from "@/lib/storefront-host";

export type ShareFormat = "story" | "square";

export const SHARE_FORMATS: { value: ShareFormat; label: string }[] = [
  { value: "story", label: "Status (tall)" },
  { value: "square", label: "Square" },
];

type Shareable = {
  slug: string;
  short_code: string;
  title: string;
  variants: { price: number; is_active?: boolean }[];
};

/** The short address: cartopia.ng/p/ab12cd. */
export const shortLink = (p: Pick<Shareable, "short_code">) => marketplaceUrl(`/p/${p.short_code}`);

export const pictureUrl = (p: Pick<Shareable, "slug">, format: ShareFormat) =>
  `${env.apiUrl}/api/v1/products/${encodeURIComponent(p.slug)}/share-image?format=${format}`;

/** What goes with the picture or the link: "Italian loafers · ₦18,500 / https://…". */
export function shareText(p: Shareable): string {
  const prices = p.variants.filter((v) => v.is_active !== false).map((v) => v.price);
  const price = prices.length
    ? `${prices.length > 1 && Math.min(...prices) !== Math.max(...prices) ? "from " : ""}${formatNaira(Math.min(...prices))}`
    : "";
  return `${p.title}${price ? ` · ${price}` : ""}\n${shortLink(p)}`;
}

export const canShareFiles = (file: File) =>
  typeof navigator !== "undefined" && !!navigator.canShare?.({ files: [file] });

export async function fetchPicture(p: Shareable, format: ShareFormat): Promise<File> {
  const res = await fetch(pictureUrl(p, format));
  if (!res.ok) throw new Error("Couldn't make the picture. Try again in a moment.");
  return new File([await res.blob()], `${p.slug}-${format}.jpg`, { type: "image/jpeg" });
}

/** Pictures sent together, and products listed in one message (WhatsApp takes about this many). */
export const MAX_PICTURES = 10;
export const MAX_LISTED = 30;

const priceOf = (p: Shareable) => {
  const prices = p.variants.filter((v) => v.is_active !== false).map((v) => v.price);
  if (!prices.length) return "";
  const low = Math.min(...prices);
  return `${low !== Math.max(...prices) ? "from " : ""}${formatNaira(low)}`;
};

/** One message for several products: name, price and link each, easy to post to a group. */
export function shareListText(products: Shareable[]): string {
  return products
    .slice(0, MAX_LISTED)
    .map((p) => `${p.title}${priceOf(p) ? ` · ${priceOf(p)}` : ""}\n${shortLink(p)}`)
    .join("\n\n");
}

export async function fetchPictures(products: Shareable[], format: ShareFormat): Promise<File[]> {
  return Promise.all(products.slice(0, MAX_PICTURES).map((p) => fetchPicture(p, format)));
}

export const canShareAll = (files: File[]) =>
  typeof navigator !== "undefined" && !!navigator.canShare?.({ files });

/** Keeps the files on a device with no share menu (a computer). */
export function saveFiles(files: File[]) {
  for (const file of files) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = file.name;
    link.click();
    URL.revokeObjectURL(link.href);
  }
}
