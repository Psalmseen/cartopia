"use client";

import { useState } from "react";
import { useFormContext, useWatch } from "react-hook-form";

import { onEnter } from "@/components/seller/products/size-helpers";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { fillVariants, inScope, type BulkFill, type ProductFormValues } from "@/lib/product-form";

/** Enter price and stock once, for every variant or for one size or colour. */
export function BulkFillPanel() {
  const { control, setValue, getValues, trigger, formState } = useFormContext<ProductFormValues>();
  const [options, variants, fulfilment, negotiable] = useWatch({
    control,
    name: ["options", "variants", "fulfilment_type", "is_negotiable"],
  });
  const [scope, setScope] = useState("");
  const [price, setPrice] = useState<number | null>(null);
  const [was, setWas] = useState<number | null>(null);
  const [floor, setFloor] = useState<number | null>(null);
  const [stock, setStock] = useState("");
  const [done, setDone] = useState("");
  const tracksStock = fulfilment === "in_stock";

  const choices = options.flatMap((o) =>
    o.values.map((value) => ({ option: o.name.trim(), value })),
  );
  // A choice can disappear while it's selected (the value was removed).
  const only = choices.find((c) => `${c.option}\u0000${c.value}` === scope);
  const covered = variants.filter((v) => inScope(v, only)).length;
  const changes: BulkFill = {
    ...(price != null && { price }),
    ...(was != null && { compare_at_price: was }),
    ...(negotiable && floor != null && { min_offer_price: floor }),
    ...(tracksStock && stock !== "" && { stock_quantity: stock }),
  };
  const empty = !Object.keys(changes).length;

  const apply = (next: BulkFill, said: string) => {
    setValue("variants", fillVariants(getValues("variants"), next, only), { shouldDirty: true });
    if (formState.isSubmitted) trigger("variants");
    setDone(`${said} ${covered} ${covered === 1 ? "variant" : "variants"}.`);
  };
  const fill = () => !empty && apply(changes, "Filled");

  return (
    <fieldset className="border-border bg-surface-muted/50 flex flex-col gap-3 rounded-md border p-3">
      <legend className="px-1 text-sm font-semibold">Fill many at once</legend>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" onKeyDown={onEnter(fill)}>
        <label className="flex flex-col gap-1 text-xs font-medium">
          Apply to
          <Select value={only ? scope : ""} onChange={(e) => setScope(e.target.value)}>
            <option value="">All variants</option>
            {choices.map((c) => (
              <option key={`${c.option} ${c.value}`} value={`${c.option}\u0000${c.value}`}>
                {c.option}: {c.value}
              </option>
            ))}
          </Select>
        </label>
        <label className="flex flex-col gap-1 text-xs font-medium">
          Price for all
          <MoneyInput value={price} onChange={setPrice} />
        </label>
        {tracksStock && (
          <label className="flex flex-col gap-1 text-xs font-medium">
            Stock for each
            <Input
              inputMode="numeric"
              value={stock}
              onChange={(e) => setStock(e.target.value.replace(/\D/g, ""))}
            />
          </label>
        )}
        <label className="flex flex-col gap-1 text-xs font-medium">
          Was price (optional)
          <MoneyInput value={was} onChange={setWas} />
        </label>
        {negotiable && (
          <label className="flex flex-col gap-1 text-xs font-medium">
            Lowest offer (hidden)
            <MoneyInput value={floor} onChange={setFloor} />
          </label>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" disabled={empty} onClick={fill}>
          Fill in
        </Button>
        <Button
          size="sm"
          variant="ghost"
          onClick={() => apply({ is_active: false }, "Stopped selling")}
        >
          Don&apos;t sell these
        </Button>
        <Button size="sm" variant="ghost" onClick={() => apply({ is_active: true }, "Selling")}>
          Sell these
        </Button>
        <p className="text-muted text-xs" aria-live="polite">
          {done}
        </p>
      </div>
    </fieldset>
  );
}
