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
