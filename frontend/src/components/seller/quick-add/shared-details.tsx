"use client";

import { useState, type ReactNode } from "react";

import { CategorySelect } from "@/components/seller/products/category-select";
import { ChipsInput } from "@/components/seller/products/chips-input";
import { SizeHelpers } from "@/components/seller/products/size-helpers";
import { Card, CardContent } from "@/components/ui/card";
import { Input, Select } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import type { Shared } from "@/lib/quick-add";
import { addValues, expandRange } from "@/lib/size-ranges";

function Labelled({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-medium">
      {label}
      {children}
    </label>
  );
}

/** The details every product in the batch starts with. */
export function SharedDetails({
  value,
  onChange,
}: {
  value: Shared;
  onChange: (next: Shared) => void;
}) {
  const set = (changes: Partial<Shared>) => onChange({ ...value, ...changes });
  const [full, setFull] = useState(false);
  const addSizes = (sizes: string[]) => {
    const next = addValues(value.sizes, sizes);
    setFull(next.dropped > 0);
    set({ sizes: next.values });
  };
  const preorder = value.fulfilment_type === "on_request";

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <h2 className="text-lg font-semibold">Details for all of them</h2>
        <Labelled label="Name">
          <Input
            value={value.name}
            placeholder="e.g. Italian leather loafers"
            onChange={(e) => set({ name: e.target.value })}
          />
        </Labelled>
        <div className="flex flex-col gap-1.5 text-sm font-medium">
          Category
          <CategorySelect value={value.category_id} onChange={(id) => set({ category_id: id })} />
        </div>
        <div className="grid gap-4 sm:grid-cols-2">
          <Labelled label="How you sell it">
            <Select
              value={value.fulfilment_type}
              onChange={(e) =>
                set({ fulfilment_type: e.target.value as Shared["fulfilment_type"] })
              }
            >
              <option value="in_stock">I have it in stock</option>
              <option value="on_request">Pre-order (confirm availability)</option>
            </Select>
          </Labelled>
          <Labelled label="Price">
            <MoneyInput value={value.price} onChange={(price) => set({ price })} />
          </Labelled>
          {preorder ? (
            <Labelled label="Days to get it">
              <Input
                inputMode="numeric"
                value={value.lead_time_days}
                onChange={(e) => set({ lead_time_days: e.target.value.replace(/\D/g, "") })}
              />
            </Labelled>
          ) : (
            <Labelled label="How many of each">
              <Input
                inputMode="numeric"
                value={value.stock}
                onChange={(e) => set({ stock: e.target.value.replace(/\D/g, "") })}
              />
            </Labelled>
          )}
        </div>
        <div className="flex flex-col gap-1.5 text-sm font-medium">
          Sizes (optional)
          <ChipsInput
            label="Sizes"
            placeholder="Type a size or a range like 38-42"
            values={value.sizes}
            onChange={(sizes) => set({ sizes })}
            onTyped={(text) => {
              const sizes = expandRange(text);
              if (sizes) addSizes(sizes);
              return !!sizes;
            }}
          />
          <SizeHelpers onAdd={addSizes} />
          {full && <p className="text-danger text-xs">Only 30 sizes fit.</p>}
        </div>
        <div className="flex flex-col gap-1.5 text-sm font-medium">
          Colours (optional)
          <ChipsInput
            label="Colours"
            placeholder="Type a colour, press Enter"
            values={value.colours}
            onChange={(colours) => set({ colours })}
          />
        </div>
        <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="size-4 accent-[var(--primary)]"
              checked={value.is_negotiable}
              onChange={(e) => set({ is_negotiable: e.target.checked })}
            />
            Price is negotiable
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="size-4 accent-[var(--primary)]"
              checked={value.is_returnable}
              onChange={(e) => set({ is_returnable: e.target.checked })}
            />
            Accept returns
          </label>
        </div>
      </CardContent>
    </Card>
  );
}
