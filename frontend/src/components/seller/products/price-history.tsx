"use client";

import { ArrowDownRight, ArrowUpRight } from "lucide-react";

import { Spinner } from "@/components/ui/spinner";
import { usePriceHistory } from "@/lib/catalog";
import { formatNaira } from "@/lib/money";

export function PriceHistory({ variantId }: { variantId: string }) {
  const { data, isPending } = usePriceHistory(variantId);
  if (isPending) return <Spinner />;
  if (!data?.length) return <p className="text-muted text-sm">No price changes yet.</p>;
  return (
    <ol className="flex max-h-56 flex-col gap-1.5 overflow-y-auto text-sm">
      {data.map((h) => {
        const up = h.new_price > h.old_price;
        const Icon = up ? ArrowUpRight : ArrowDownRight;
        return (
          <li key={h.changed_at} className="flex items-center gap-2">
            <Icon className={up ? "text-danger size-4" : "text-success size-4"} aria-hidden />
            <span className="tabular-nums">
              {formatNaira(h.old_price)} → <strong>{formatNaira(h.new_price)}</strong>
            </span>
            <span className="text-muted ml-auto text-xs">
              {new Date(h.changed_at).toLocaleString("en-NG", {
                dateStyle: "medium",
                timeStyle: "short",
              })}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
