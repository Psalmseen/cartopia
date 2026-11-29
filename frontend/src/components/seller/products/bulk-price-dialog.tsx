"use client";

import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { messageOf } from "@/lib/api/errors";
import { useBulkPrice, type ProductListItem } from "@/lib/catalog";
import { formatNaira } from "@/lib/money";

type Mode = "increase" | "decrease" | "set";
const ROUNDING = [1, 10, 50, 100, 500, 1000] as const;

/** Mirrors the backend rounding (catalog_service.round_price) for the preview. */
function preview(price: number, mode: Mode, percent: number, setTo: number | null, round: number) {
  const raw =
    mode === "set" ? (setTo ?? 0) : price * (1 + (mode === "increase" ? percent : -percent) / 100);
  const step = round * 100;
  return Math.max(step, Math.floor(raw / step + 0.5) * step);
}

export function BulkPriceDialog({
  products,
  onClose,
}: {
  products: ProductListItem[];
  onClose: () => void;
}) {
  const bulk = useBulkPrice();
  const [mode, setMode] = useState<Mode>("increase");
  const [percent, setPercent] = useState("10");
  const [setTo, setSetTo] = useState<number | null>(null);
  const [round, setRound] = useState<(typeof ROUNDING)[number]>(100);
  const variants = products.flatMap((p) => p.variants.map((v) => ({ ...v, title: p.title })));
  const pct = Number(percent);
  const valid =
    mode === "set" ? !!setTo && setTo > 0 : pct > 0 && pct <= (mode === "decrease" ? 90 : 500);

  const apply = () =>
    bulk.mutate(
      {
        variant_ids: variants.map((v) => v.id),
        mode: mode === "set" ? "set" : "percent",
        value: mode === "set" ? setTo! : mode === "increase" ? pct : -pct,
        round_to_naira: round,
      },
      { onSuccess: onClose },
    );

  return (
    <Dialog
      open
      onClose={onClose}
      title="Change prices"
      description={`${variants.length} price${variants.length === 1 ? "" : "s"} across ${products.length} product${products.length === 1 ? "" : "s"}`}
    >
      <FormError message={bulk.error ? messageOf(bulk.error) : null} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Change">
          <Select value={mode} onChange={(e) => setMode(e.target.value as Mode)}>
            <option value="increase">Increase by %</option>
            <option value="decrease">Decrease by %</option>
            <option value="set">Set exact price</option>
          </Select>
        </Field>
        {mode === "set" ? (
          <Field label="New price">
            <MoneyInput value={setTo} onChange={setSetTo} />
          </Field>
        ) : (
          <Field label="Percentage">
            <Input
              inputMode="decimal"
              value={percent}
              onChange={(e) => setPercent(e.target.value)}
            />
          </Field>
        )}
        <Field label="Round to nearest" className="sm:col-span-2">
          <Select
            value={round}
            onChange={(e) => setRound(Number(e.target.value) as (typeof ROUNDING)[number])}
          >
            {ROUNDING.map((r) => (
              <option key={r} value={r}>
                {r === 1 ? "₦1 (no rounding)" : formatNaira(r * 100)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {valid && (
        <div className="border-border rounded-md border">
          <p className="border-border text-muted border-b px-3 py-2 text-xs font-semibold uppercase">
            Preview
          </p>
          <ul className="divide-border max-h-48 divide-y overflow-y-auto text-sm">
            {variants.slice(0, 20).map((v) => (
              <li key={v.id} className="flex items-center gap-2 px-3 py-2">
                <span className="min-w-0 flex-1 truncate">
                  {v.title}
                  {v.label !== "Default" && <span className="text-muted"> · {v.label}</span>}
                </span>
                <span className="text-muted tabular-nums line-through">{formatNaira(v.price)}</span>
                <span className="font-medium tabular-nums">
                  {formatNaira(preview(v.price, mode, pct, setTo, round))}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button disabled={!valid} loading={bulk.isPending} onClick={apply}>
          Update prices
        </Button>
      </div>
    </Dialog>
  );
}
