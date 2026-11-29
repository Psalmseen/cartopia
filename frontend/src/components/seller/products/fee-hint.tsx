"use client";

import { useDeferredValue } from "react";
import { useFormContext, useWatch } from "react-hook-form";

import { formatNaira } from "@/lib/money";
import { useFeePreview } from "@/lib/payouts";
import type { ProductFormValues } from "@/lib/product-form";

/** "You'll receive ₦X after fees" (plan §5.7). */
export function FeeHint() {
  const { control } = useFormContext<ProductFormValues>();
  const [variants, categoryId] = useWatch({ control, name: ["variants", "category_id"] });
  const price = useDeferredValue(variants.find((v) => v.price)?.price);
  const { data } = useFeePreview(price, categoryId);
  if (!data || !price) return null;
  return (
    <p className="bg-primary-soft text-primary-soft-foreground rounded-md px-3 py-2 text-sm">
      At {formatNaira(price)} you&apos;ll receive <strong>{formatNaira(data.you_receive)}</strong>{" "}
      after fees{data.commission ? ` (Cartopia fee ${formatNaira(data.commission)})` : ""}.
    </p>
  );
}
