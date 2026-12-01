import { z } from "@/lib/zod";

import type { Product, ProductInput } from "@/lib/catalog";

/** The API's limit on combinations of option values. */
export const MAX_VARIANTS = 100;

type Options = { name: string; values: string[] }[];

/** How many variants the options make (those still being filled in don't count). */
export const combinationCount = (options: Options) =>
  options
    .filter((o) => o.name.trim() && o.values.length)
    .reduce((total, o) => total * o.values.length, 1);

/** Client-side mirror of app/schemas/product.py for instant feedback. */
export const variantSchema = z.object({
  id: z.string().optional(),
  option_values: z.record(z.string(), z.string()),
  sku: z.string().max(64).optional(),
  price: z.number({ error: "Enter a price" }).positive("Enter a price").nullable(),
  compare_at_price: z.number().positive().nullable(),
  min_offer_price: z.number().positive().nullable(),
  stock_quantity: z.string(),
  is_active: z.boolean(),
});

export const productSchema = z
  .object({
    title: z.string().trim().min(3, "Give your product a title").max(140),
    category_id: z.string().min(1, "Choose a category"),
    description: z.string().max(5000),
    brand: z.string().max(60),
    condition: z.enum(["new", "used", "refurbished"]),
    tags: z.array(z.string()).max(10),
    fulfilment_type: z.enum(["in_stock", "on_request"]),
    lead_time_days: z.string(),
    is_negotiable: z.boolean(),
    allow_instalments: z.boolean(),
    is_returnable: z.boolean(),
    options: z
      .array(
        z.object({
          name: z.string().trim().min(1, "Name this option").max(30),
          values: z.array(z.string()).min(1, "Add at least one value"),
        }),
      )
      .max(3),
    variants: z.array(variantSchema).min(1),
  })
  .superRefine((v, ctx) => {
    if (combinationCount(v.options) > MAX_VARIANTS)
      ctx.addIssue({
        code: "custom",
        path: ["options"],
        message: `Remove some values: the limit is ${MAX_VARIANTS} combinations`,
      });
    if (v.fulfilment_type === "on_request") {
      const n = Number(v.lead_time_days);
      if (!Number.isInteger(n) || n < 1 || n > 60)
        ctx.addIssue({ code: "custom", path: ["lead_time_days"], message: "Enter 1 to 60 days" });
    }
    v.variants.forEach((row, i) => {
      if (row.price == null)
        ctx.addIssue({ code: "custom", path: ["variants", i, "price"], message: "Enter a price" });
      if (row.price != null && row.compare_at_price != null && row.compare_at_price <= row.price)
        ctx.addIssue({
          code: "custom",
          path: ["variants", i, "compare_at_price"],
          message: "Must be higher than the price",
        });
      if (
        v.is_negotiable &&
        row.price != null &&
        row.min_offer_price != null &&
        row.min_offer_price > row.price
      )
        ctx.addIssue({
          code: "custom",
          path: ["variants", i, "min_offer_price"],
          message: "Can't be above the price",
        });
      if (v.fulfilment_type === "in_stock" && !/^\d+$/.test(row.stock_quantity))
        ctx.addIssue({
          code: "custom",
          path: ["variants", i, "stock_quantity"],
          message: "Enter a number",
        });
    });
  });

export type ProductFormValues = z.infer<typeof productSchema>;
export type VariantRow = ProductFormValues["variants"][number];

export const emptyVariant = (
  option_values: Record<string, string> = {},
  price: number | null = null,
): VariantRow => ({
  option_values,
  sku: "",
  price,
  compare_at_price: null,
  min_offer_price: null,
  stock_quantity: "0",
  is_active: true,
});

export function toFormValues(p?: Product): ProductFormValues {
  if (!p) {
    return {
      title: "",
      category_id: "",
      description: "",
      brand: "",
      condition: "new",
      tags: [],
      fulfilment_type: "in_stock",
      lead_time_days: "",
      is_negotiable: false,
      allow_instalments: true,
      is_returnable: true,
      options: [],
      variants: [emptyVariant()],
    };
  }
  return {
    title: p.title,
    category_id: p.category.id,
    description: p.description,
    brand: p.brand ?? "",
    condition: p.condition,
    tags: p.tags,
    fulfilment_type: p.fulfilment_type,
    lead_time_days: p.lead_time_days ? String(p.lead_time_days) : "",
    is_negotiable: p.is_negotiable,
    allow_instalments: p.allow_instalments,
    is_returnable: p.is_returnable,
    options: p.options.map((o) => ({ name: o.name, values: o.values })),
    variants: p.variants.map((v) => ({
      id: v.id,
      option_values: v.option_values,
      sku: v.sku ?? "",
      price: v.price,
      compare_at_price: v.compare_at_price,
      min_offer_price: v.min_offer_price,
      stock_quantity: String(v.stock_quantity ?? 0),
      is_active: v.is_active,
    })),
  };
}

export function toPayload(v: ProductFormValues): ProductInput {
  const onRequest = v.fulfilment_type === "on_request";
  return {
    title: v.title.trim(),
    category_id: v.category_id,
    description: v.description,
    brand: v.brand.trim() || null,
    condition: v.condition,
    tags: v.tags,
    fulfilment_type: v.fulfilment_type,
    lead_time_days: onRequest ? Number(v.lead_time_days) : null,
    is_negotiable: v.is_negotiable,
    allow_instalments: v.allow_instalments,
    is_returnable: v.is_returnable,
    options: v.options,
    variants: v.variants.map((row) => ({
      id: row.id,
      option_values: row.option_values,
      sku: row.sku?.trim() || null,
      price: row.price!,
      compare_at_price: row.compare_at_price,
      min_offer_price: v.is_negotiable ? row.min_offer_price : null,
      stock_quantity: onRequest ? null : Number(row.stock_quantity),
      is_active: row.is_active,
    })),
  };
}

const key = (values: Record<string, string>, names: string[]) =>
  names.map((n) => values[n] ?? "").join("\u0000");

/** Rebuild the variant grid from options, keeping prices/stock of combinations that still exist. */
export function regenerateVariants(
  options: ProductFormValues["options"],
  current: VariantRow[],
): VariantRow[] {
  const usable = options.filter((o) => o.name.trim() && o.values.length);
  if (!usable.length) {
    const first = current[0];
    return [first ? { ...first, option_values: {} } : emptyVariant()];
  }
  const names = usable.map((o) => o.name.trim());
  let combos: Record<string, string>[] = [{}];
  for (const o of usable) {
    combos = combos.flatMap((c) => o.values.map((val) => ({ ...c, [o.name.trim()]: val })));
  }
  const existing = new Map(current.map((row) => [key(row.option_values, names), row]));
  const defaultPrice = current.find((r) => r.price != null)?.price ?? null;
  return combos.slice(0, MAX_VARIANTS).map((combo) => {
    const match = existing.get(key(combo, names));
    return match ? { ...match, option_values: combo } : emptyVariant(combo, defaultPrice);
  });
}

export type BulkFill = Partial<
  Pick<
    VariantRow,
    "price" | "compare_at_price" | "min_offer_price" | "stock_quantity" | "is_active"
  >
>;

/** Which variants a bulk change covers: all, or those with one option value (e.g. size 40). */
export const inScope = (row: VariantRow, only?: { option: string; value: string }) =>
  !only || row.option_values[only.option] === only.value;

/** Sets the given fields on every variant in scope; fields left out stay as they are. */
export function fillVariants(
  rows: VariantRow[],
  changes: BulkFill,
  only?: { option: string; value: string },
): VariantRow[] {
  return rows.map((row) => (inScope(row, only) ? { ...row, ...changes } : row));
}

export const variantLabel = (
  values: Record<string, string>,
  options: ProductFormValues["options"],
) =>
  options.length
    ? options
        .map((o) => values[o.name.trim()])
        .filter(Boolean)
        .join(" / ")
    : "Default";
