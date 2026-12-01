/** Turning a batch of photos with shared details into product drafts. */
import type { ProductInput } from "@/lib/catalog";
import {
  combinationCount,
  emptyVariant,
  fillVariants,
  MAX_VARIANTS,
  productSchema,
  regenerateVariants,
  toFormValues,
  toPayload,
} from "@/lib/product-form";

/** What the seller sets once for the whole batch. */
export type Shared = {
  name: string;
  category_id: string;
  fulfilment_type: "in_stock" | "on_request";
  lead_time_days: string;
  /** Kobo. */
  price: number | null;
  stock: string;
  sizes: string[];
  colours: string[];
  is_negotiable: boolean;
  is_returnable: boolean;
};

export const EMPTY_SHARED: Shared = {
  name: "",
  category_id: "",
  fulfilment_type: "in_stock",
  lead_time_days: "",
  price: null,
  stock: "1",
  sizes: [],
  colours: [],
  is_negotiable: false,
  is_returnable: true,
};

/** One product-to-be: what differs from the shared details. */
export type Own = { name: string; price: number | null };

/** A plain first description the seller can improve; never the vendor's own words. */
export function starterDescription(name: string, shared: Shared): string {
  return [
    `${name}.`,
    shared.sizes.length ? `Sizes: ${shared.sizes.join(", ")}.` : "",
    shared.colours.length ? `Colours: ${shared.colours.join(", ")}.` : "",
    "Message me in the chat if you have any questions.",
  ]
    .filter(Boolean)
    .join(" ");
}

const PROBLEMS: Record<string, string> = {
  category_id: "Choose a category for all products",
  title: "Give it a name of at least 3 letters",
  lead_time_days: "Enter how many days it takes to get it (1 to 60)",
  price: "Enter a price",
  stock_quantity: "Enter how many you have of each",
};

export type Draft = { body: ProductInput } | { problem: string };

/** The product to create for one item, or what's still missing. */
export function draftFor(shared: Shared, own: Own): Draft {
  const name = (own.name.trim() || shared.name.trim()).slice(0, 140);
  const options = [
    { name: "Size", values: shared.sizes },
    { name: "Colour", values: shared.colours },
  ].filter((o) => o.values.length);
  if (combinationCount(options) > MAX_VARIANTS) {
    return { problem: `Too many sizes and colours: the limit is ${MAX_VARIANTS} combinations` };
  }
  const price = own.price ?? shared.price;
  const variants = fillVariants(regenerateVariants(options, [emptyVariant({}, price)]), {
    price,
    stock_quantity: shared.stock,
  });
  const parsed = productSchema.safeParse({
    ...toFormValues(),
    title: name,
    category_id: shared.category_id,
    description: starterDescription(name, shared),
    fulfilment_type: shared.fulfilment_type,
    lead_time_days: shared.lead_time_days,
    is_negotiable: shared.is_negotiable,
    is_returnable: shared.is_returnable,
    options,
    variants,
  });
  if (parsed.success) return { body: toPayload(parsed.data) };
  const issue = parsed.error.issues[0];
  const field = [...issue.path].reverse().find((p) => typeof p === "string") as string;
  return { problem: PROBLEMS[field] ?? issue.message };
}

export type Batch<P> = (Own & { id: number; photos: P[] })[];

export const MAX_PHOTOS_EACH = 10; // the API's limit per product

/** Puts an item's photos with the item above it (more pictures of the same thing). */
export function mergeUp<P>(items: Batch<P>, id: number): Batch<P> {
  const at = items.findIndex((i) => i.id === id);
  if (at < 1 || items[at - 1].photos.length + items[at].photos.length > MAX_PHOTOS_EACH) {
    return items;
  }
  const above = items[at - 1];
  const merged = { ...above, photos: [...above.photos, ...items[at].photos] };
  return [...items.slice(0, at - 1), merged, ...items.slice(at + 1)];
}

/** Back to one item per photo. `nextId` numbers the new items. */
export function split<P>(items: Batch<P>, id: number, nextId: () => number): Batch<P> {
  return items.flatMap((item) =>
    item.id !== id
      ? [item]
      : item.photos.map((photo, i) =>
          i === 0
            ? { ...item, photos: [photo] }
            : { id: nextId(), name: "", price: null, photos: [photo] },
        ),
  );
}
