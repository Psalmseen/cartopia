"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { MoneyInput } from "@/components/ui/money-input";
import type { SearchFilters, SearchResult } from "@/lib/marketplace";
import { formatNaira } from "@/lib/money";

type Props = {
  filters: SearchFilters;
  facets: SearchResult["facets"] | undefined;
  onChange: (next: SearchFilters) => void;
  hideCategory?: boolean;
  categoryLinks?: { label: string; value: string; count: number }[];
  hideLocation?: boolean;
};

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="border-border flex flex-col gap-2 border-b pb-4">
      <legend className="mb-1 text-sm font-semibold">{title}</legend>
      {children}
    </fieldset>
  );
}

function Check({
  label,
  count,
  checked,
  onChange,
}: {
  label: string;
  count?: number;
  checked: boolean;
  onChange: (v: boolean) => void;
}) {
  return (
    <label className="flex cursor-pointer items-center gap-2 text-sm">
      <input
        type="checkbox"
        className="size-4 accent-[var(--primary)]"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span className="flex-1">{label}</span>
      {count != null && <span className="text-muted text-xs tabular-nums">{count}</span>}
    </label>
  );
}

const toggle = <T,>(list: T[] | undefined, v: T, on: boolean) =>
  on ? [...(list ?? []), v] : (list ?? []).filter((x) => x !== v);

export function Filters({ filters: f, facets, onChange, categoryLinks, hideLocation }: Props) {
  const [min, setMin] = useState<number | null>(f.min_price ?? null);
  const [max, setMax] = useState<number | null>(f.max_price ?? null);
  const set = (patch: Partial<SearchFilters>) => onChange({ ...f, ...patch, page: undefined });

  return (
    <div className="flex flex-col gap-4">
      {categoryLinks && categoryLinks.length > 0 && (
        <Group title="Category">
          {categoryLinks.map((c) => (
            <Check
              key={c.value}
              label={c.label}
              count={c.count}
              checked={f.category === c.value}
              onChange={(on) => set({ category: on ? c.value : undefined })}
            />
          ))}
        </Group>
      )}

      <Group title="Price">
        <div className="grid grid-cols-2 gap-2">
          <MoneyInput aria-label="Minimum price" placeholder="Min" value={min} onChange={setMin} />
          <MoneyInput aria-label="Maximum price" placeholder="Max" value={max} onChange={setMax} />
        </div>
        {facets?.price_min != null && (
          <p className="text-muted text-xs">
            {formatNaira(facets.price_min)} – {formatNaira(facets.price_max)}
          </p>
        )}
        <Button
          size="sm"
          variant="secondary"
          onClick={() => set({ min_price: min ?? undefined, max_price: max ?? undefined })}
        >
          Apply price
        </Button>
      </Group>

      <Group title="Availability">
        {(facets?.fulfilment ?? []).map((v) => (
          <Check
            key={v.value}
            label={v.value === "on_request" ? "Pre-order (seller confirms)" : "In stock, ships now"}
            count={v.count}
            checked={f.fulfilment === v.value}
            onChange={(on) =>
              set({ fulfilment: on ? (v.value as SearchFilters["fulfilment"]) : undefined })
            }
          />
        ))}
        <Check
          label="Hide out of stock"
          checked={!!f.in_stock}
          onChange={(on) => set({ in_stock: on || undefined })}
        />
      </Group>

      <Group title="Deals">
        <Check
          label="Negotiable price"
          count={facets?.negotiable}
          checked={!!f.negotiable}
          onChange={(on) => set({ negotiable: on || undefined })}
        />
        <Check
          label="Pay in 2 instalments"
          count={facets?.instalments}
          checked={!!f.instalments}
          onChange={(on) => set({ instalments: on || undefined })}
        />
        <Check
          label="Rated 4 stars and up"
          count={facets?.top_rated}
          checked={!!f.top_rated}
          onChange={(on) => set({ top_rated: on || undefined })}
        />
      </Group>

      {(facets?.conditions.length ?? 0) > 0 && (
        <Group title="Condition">
          {facets!.conditions.map((v) => (
            <Check
              key={v.value}
              label={v.label}
              count={v.count}
              checked={!!f.condition?.includes(v.value as "new")}
              onChange={(on) => set({ condition: toggle(f.condition, v.value as "new", on) })}
            />
          ))}
        </Group>
      )}

      {!hideLocation && (facets?.states.length ?? 0) > 0 && (
        <Group title="Seller location">
          {facets!.states.map((v) => (
            <Check
              key={v.value}
              label={v.label}
              count={v.count}
              checked={!!f.state?.includes(v.value)}
              onChange={(on) => set({ state: toggle(f.state, v.value, on) })}
            />
          ))}
        </Group>
      )}
    </div>
  );
}
