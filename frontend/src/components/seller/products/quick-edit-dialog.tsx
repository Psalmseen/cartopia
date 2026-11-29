"use client";

import { History } from "lucide-react";
import { useState } from "react";

import { FormError } from "@/components/auth/form-error";
import { PriceHistory } from "@/components/seller/products/price-history";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { messageOf } from "@/lib/api/errors";
import { useQuickPrice, useQuickStock, type ProductListItem } from "@/lib/catalog";

type Row = { price: number | null; stock: string };

/** Edit prices and stock in place, without opening the full product editor (plan §5.10). */
export function QuickEditDialog({
  product,
  onClose,
}: {
  product: ProductListItem;
  onClose: () => void;
}) {
  const tracksStock = product.fulfilment_type === "in_stock";
  const initial = Object.fromEntries(
    product.variants.map((v) => [v.id, { price: v.price, stock: String(v.stock_quantity ?? 0) }]),
  ) as Record<string, Row>;
  const [rows, setRows] = useState(initial);
  const [historyFor, setHistoryFor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const price = useQuickPrice();
  const stock = useQuickStock();

  const save = async () => {
    setError(null);
    try {
      for (const v of product.variants) {
        const row = rows[v.id];
        if (!row.price || row.price <= 0) throw new Error(`Enter a price for ${v.label}`);
        if (row.price !== v.price) {
          // Keep the "was" price only if it's still above the new price.
          const compareAt =
            v.compare_at_price && v.compare_at_price > row.price ? v.compare_at_price : null;
          await price.mutateAsync({ variantId: v.id, price: row.price, compareAt });
        }
        const n = Number(row.stock);
        if (tracksStock && n !== (v.stock_quantity ?? 0)) {
          if (!Number.isInteger(n) || n < 0) throw new Error(`Enter a valid stock for ${v.label}`);
          await stock.mutateAsync({ variantId: v.id, stock: n });
        }
      }
      onClose();
    } catch (e) {
      setError(messageOf(e));
    }
  };

  return (
    <Dialog open onClose={onClose} title="Update price & stock" description={product.title}>
      <FormError message={error} />
      <div className="flex max-h-[55vh] flex-col gap-3 overflow-y-auto pr-1">
        {product.variants.map((v) => (
          <div key={v.id} className="border-border rounded-md border p-3">
            <div className="mb-2 flex items-center justify-between">
              <span className="text-sm font-medium">{v.label}</span>
              <Button
                variant="link"
                size="sm"
                onClick={() => setHistoryFor(historyFor === v.id ? null : v.id)}
              >
                <History aria-hidden /> History
              </Button>
            </div>
            <div className="grid grid-cols-[1fr_auto] gap-2">
              <MoneyInput
                aria-label={`Price for ${v.label}`}
                value={rows[v.id].price}
                onChange={(kobo) => setRows((r) => ({ ...r, [v.id]: { ...r[v.id], price: kobo } }))}
              />
              {tracksStock && (
                <Input
                  aria-label={`Stock for ${v.label}`}
                  inputMode="numeric"
                  className="w-24"
                  value={rows[v.id].stock}
                  onChange={(e) =>
                    setRows((r) => ({ ...r, [v.id]: { ...r[v.id], stock: e.target.value } }))
                  }
                />
              )}
            </div>
            {historyFor === v.id && (
              <div className="border-border mt-3 border-t pt-3">
                <PriceHistory variantId={v.id} />
              </div>
            )}
          </div>
        ))}
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button loading={price.isPending || stock.isPending} onClick={save}>
          Save changes
        </Button>
      </div>
    </Dialog>
  );
}
