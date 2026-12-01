"use client";

import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Controller, useFormContext, useWatch } from "react-hook-form";

import { BulkFillPanel } from "@/components/seller/products/bulk-fill";
import { ChipsInput } from "@/components/seller/products/chips-input";
import { FeeHint } from "@/components/seller/products/fee-hint";
import { SizeHelpers } from "@/components/seller/products/size-helpers";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import {
  combinationCount,
  MAX_VARIANTS,
  regenerateVariants,
  variantLabel,
  type ProductFormValues,
} from "@/lib/product-form";
import { addValues, expandRange, isSizeOption, MAX_VALUES } from "@/lib/size-ranges";
import { cn } from "@/lib/utils";

const SUGGESTED = ["Size", "Colour", "Material", "Storage", "Length"];

export function VariantsEditor() {
  const { control, setValue, getValues, formState, register } = useFormContext<ProductFormValues>();
  const [options, variants, fulfilment, negotiable] = useWatch({
    control,
    name: ["options", "variants", "fulfilment_type", "is_negotiable"],
  });
  const tracksStock = fulfilment === "in_stock";
  const errors = formState.errors.variants;

  const setOptions = (next: ProductFormValues["options"]) => {
    setValue("options", next, { shouldDirty: true });
    setValue("variants", regenerateVariants(next, getValues("variants")), { shouldDirty: true });
  };

  const unusedName =
    SUGGESTED.find((s) => !options.some((o) => o.name.toLowerCase() === s.toLowerCase())) ?? "";
  const combinations = combinationCount(options);

  // What the last quick add did, with a way back if "38-42" was meant as one size.
  const [added, setAdded] = useState<{
    option: number;
    message: string;
    typed?: string;
    before: string[];
  } | null>(null);

  const setValues = (i: number, values: string[]) =>
    setOptions(options.map((o, j) => (j === i ? { ...o, values } : o)));

  const addSizes = (i: number, sizes: string[], typed?: string) => {
    const before = options[i].values;
    const { values, dropped } = addValues(before, sizes);
    setValues(i, values);
    const count = values.length - before.length;
    const message = `Added ${count} ${count === 1 ? "size" : "sizes"}${typed ? ` from “${typed}”` : ""}.`;
    const full = dropped ? ` ${dropped} didn't fit: the limit is ${MAX_VALUES}.` : "";
    setAdded({ option: i, message: message + full, typed, before });
  };

  return (
    <div className="flex flex-col gap-5">
      {/* Options */}
      <div className="flex flex-col gap-3">
        {options.map((opt, i) => (
          <div key={i} className="border-border flex flex-col gap-2 rounded-md border p-3">
            <div className="grid gap-2 sm:grid-cols-[10rem_1fr_auto]">
              <Input
                aria-label={`Option ${i + 1} name`}
                placeholder="e.g. Size"
                value={opt.name}
                onChange={(e) =>
                  setOptions(options.map((o, j) => (j === i ? { ...o, name: e.target.value } : o)))
                }
              />
              <ChipsInput
                label={`${opt.name || "Option"} values`}
                placeholder={
                  isSizeOption(opt.name)
                    ? "Type a size or a range like 38-42"
                    : "Type a value, press Enter"
                }
                values={opt.values}
                onChange={(values) => {
                  setAdded(null);
                  setValues(i, values);
                }}
                onTyped={(text) => {
                  const sizes = isSizeOption(opt.name) ? expandRange(text) : null;
                  if (sizes) addSizes(i, sizes, text);
                  return !!sizes;
                }}
              />
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Remove option ${opt.name || i + 1}`}
                onClick={() => {
                  setAdded(null);
                  setOptions(options.filter((_, j) => j !== i));
                }}
              >
                <Trash2 />
              </Button>
            </div>
            {isSizeOption(opt.name) && <SizeHelpers onAdd={(sizes) => addSizes(i, sizes)} />}
            {added?.option === i && (
              <p className="text-muted text-xs" role="status">
                {added.message}{" "}
                {added.typed && (
                  <button
                    type="button"
                    className="text-primary font-medium underline"
                    onClick={() => {
                      setValues(i, addValues(added.before, [added.typed!]).values);
                      setAdded(null);
                    }}
                  >
                    Keep “{added.typed}” as one size
                  </button>
                )}
              </p>
            )}
          </div>
        ))}
        {options.length < 3 && (
          <Button
            variant="secondary"
            size="sm"
            className="self-start"
            onClick={() => setOptions([...options, { name: unusedName, values: [] }])}
          >
            <Plus aria-hidden />{" "}
            {options.length ? "Add another option" : "Add options like size or colour"}
          </Button>
        )}
      </div>

      {combinations > MAX_VARIANTS && (
        <Alert tone="danger" title="Too many combinations">
          These options make {combinations}; the limit is {MAX_VARIANTS}. Remove some values, or
          split this into two products.
        </Alert>
      )}

      <FeeHint />

      {variants.length > 1 && <BulkFillPanel />}

      {/* Variant rows */}
      <div className="border-border overflow-x-auto rounded-md border">
        <table className="w-full min-w-[44rem] text-sm">
          <thead className="bg-surface-muted text-muted text-left text-xs">
            <tr>
              {options.length > 0 && <th className="px-3 py-2 font-medium">Variant</th>}
              <th className="px-3 py-2 font-medium">Price</th>
              <th className="px-3 py-2 font-medium">Was price</th>
              {tracksStock && <th className="w-28 px-3 py-2 font-medium">Stock</th>}
              {negotiable && (
                <th className="px-3 py-2 font-medium" title="Hidden from buyers">
                  Lowest offer
                </th>
              )}
              <th className="w-36 px-3 py-2 font-medium">SKU</th>
              {options.length > 0 && <th className="w-16 px-3 py-2 font-medium">Sell</th>}
            </tr>
          </thead>
          <tbody className="divide-border divide-y">
            {variants.map((row, i) => {
              const rowErr = errors?.[i];
              const label = variantLabel(row.option_values, options);
              return (
                <tr
                  key={JSON.stringify(row.option_values)}
                  className={cn(!row.is_active && "opacity-50")}
                >
                  {options.length > 0 && (
                    <td className="px-3 py-2 font-medium whitespace-nowrap">{label}</td>
                  )}
                  <td className="px-2 py-2">
                    <Controller
                      control={control}
                      name={`variants.${i}.price`}
                      render={({ field }) => (
                        <MoneyInput
                          aria-label={`Price for ${label}`}
                          aria-invalid={rowErr?.price ? true : undefined}
                          value={field.value}
                          onChange={field.onChange}
                          onBlur={field.onBlur}
                        />
                      )}
                    />
                    {rowErr?.price && (
                      <p className="text-danger mt-1 text-xs">{rowErr.price.message}</p>
                    )}
                  </td>
                  <td className="px-2 py-2">
                    <Controller
                      control={control}
                      name={`variants.${i}.compare_at_price`}
                      render={({ field }) => (
                        <MoneyInput
                          aria-label={`Was price for ${label}`}
                          aria-invalid={rowErr?.compare_at_price ? true : undefined}
                          value={field.value}
                          onChange={field.onChange}
                        />
                      )}
                    />
                    {rowErr?.compare_at_price && (
                      <p className="text-danger mt-1 text-xs">{rowErr.compare_at_price.message}</p>
                    )}
                  </td>
                  {tracksStock && (
                    <td className="px-2 py-2">
                      <Input
                        aria-label={`Stock for ${label}`}
                        inputMode="numeric"
                        aria-invalid={rowErr?.stock_quantity ? true : undefined}
                        {...register(`variants.${i}.stock_quantity`)}
                      />
                    </td>
                  )}
                  {negotiable && (
                    <td className="px-2 py-2">
                      <Controller
                        control={control}
                        name={`variants.${i}.min_offer_price`}
                        render={({ field }) => (
                          <MoneyInput
                            aria-label={`Lowest offer for ${label}`}
                            aria-invalid={rowErr?.min_offer_price ? true : undefined}
                            value={field.value}
                            onChange={field.onChange}
                          />
                        )}
                      />
                      {rowErr?.min_offer_price && (
                        <p className="text-danger mt-1 text-xs">{rowErr.min_offer_price.message}</p>
                      )}
                    </td>
                  )}
                  <td className="px-2 py-2">
                    <Input aria-label={`SKU for ${label}`} {...register(`variants.${i}.sku`)} />
                  </td>
                  {options.length > 0 && (
                    <td className="px-3 py-2 text-center">
                      <input
                        type="checkbox"
                        aria-label={`Sell ${label}`}
                        className="size-4 accent-[var(--primary)]"
                        {...register(`variants.${i}.is_active`)}
                      />
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="text-muted text-xs">
        &ldquo;Was price&rdquo; shows a discount.{" "}
        {negotiable &&
          "“Lowest offer” is never shown to buyers; offers below it are declined automatically. "}
        You can change prices any time from your product list.
      </p>
    </div>
  );
}

export function LeadTimeField() {
  const { register, formState } = useFormContext<ProductFormValues>();
  return (
    <Field
      label="Estimated lead time (days)"
      error={formState.errors.lead_time_days?.message}
      hint="How long it usually takes you to get the item from your vendor and ship it"
    >
      <Input inputMode="numeric" className="max-w-40" {...register("lead_time_days")} />
    </Field>
  );
}
