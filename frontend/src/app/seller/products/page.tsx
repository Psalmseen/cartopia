"use client";

import { ImageOff, Images, PackagePlus, Plus, Search, Share2, Tags } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { BulkPriceDialog } from "@/components/seller/products/bulk-price-dialog";
import { BulkShareDialog } from "@/components/seller/products/bulk-share-dialog";
import { StatusBadge, TypeBadges } from "@/components/seller/products/product-badges";
import { QuickEditDialog } from "@/components/seller/products/quick-edit-dialog";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useSellerProducts, type ProductListItem, type ProductStatus } from "@/lib/catalog";
import { formatNairaRange } from "@/lib/money";
import { cn } from "@/lib/utils";

const TABS: { value: ProductStatus | null; label: string }[] = [
  { value: null, label: "All" },
  { value: "active", label: "Live" },
  { value: "draft", label: "Drafts" },
  { value: "archived", label: "Archived" },
];

export default function SellerProductsPage() {
  const [status, setStatus] = useState<ProductStatus | null>(null);
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query.trim());
  const { data, isPending, error } = useSellerProducts(status, q);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [editing, setEditing] = useState<ProductListItem | null>(null);
  const [bulkOpen, setBulkOpen] = useState(false);
  const [sharing, setSharing] = useState(false);

  const items = data?.items ?? [];
  const counts = data?.counts;
  const total = counts ? Object.values(counts).reduce((a, b) => a + b, 0) : 0;
  const selectedItems = items.filter((p) => selected.has(p.id));
  const toggle = (id: string) =>
    setSelected((s) => {
      const next = new Set(s);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight">Products</h1>
        <div className="flex flex-wrap gap-2">
          <Link href="/seller/quick-add" className={buttonVariants({ variant: "secondary" })}>
            <Images aria-hidden /> Add from photos
          </Link>
          <Link href="/seller/products/new" className={buttonVariants()}>
            <Plus aria-hidden /> Add product
          </Link>
        </div>
      </div>

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div role="tablist" className="flex gap-1 overflow-x-auto">
          {TABS.map((t) => {
            const n = t.value ? counts?.[t.value] : total;
            return (
              <button
                key={t.label}
                role="tab"
                aria-selected={status === t.value}
                onClick={() => {
                  setStatus(t.value);
                  setSelected(new Set());
                }}
                className={cn(
                  "rounded-full px-3 py-1.5 text-sm font-medium whitespace-nowrap",
                  status === t.value
                    ? "bg-primary text-primary-foreground"
                    : "text-muted hover:bg-surface-muted",
                )}
              >
                {t.label}
                {n != null && <span className="ml-1 opacity-75">{n}</span>}
              </button>
            );
          })}
        </div>
        <div className="relative sm:ml-auto sm:w-64">
          <Search
            className="text-muted pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden
          />
          <Input
            type="search"
            aria-label="Search your products"
            placeholder="Search products"
            className="h-10 pl-9"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      {selected.size > 0 && (
        <div className="border-primary/30 bg-primary-soft sticky top-16 z-20 flex items-center gap-3 rounded-md border px-4 py-2 text-sm">
          <span className="text-primary-soft-foreground font-medium">{selected.size} selected</span>
          <Button size="sm" onClick={() => setBulkOpen(true)}>
            <Tags aria-hidden /> Change prices
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setSharing(true)}>
            <Share2 aria-hidden /> Share
          </Button>
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto"
            onClick={() => setSelected(new Set())}
          >
            Clear
          </Button>
        </div>
      )}

      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {isPending ? (
        <Spinner />
      ) : items.length === 0 ? (
        <Card className="flex flex-col items-center gap-3 px-6 py-14 text-center">
          <PackagePlus className="text-primary size-10" aria-hidden />
          <h2 className="text-lg font-semibold">
            {total === 0 ? "Add your first product" : "No products match"}
          </h2>
          <p className="text-muted max-w-sm text-sm">
            {total === 0
              ? "List items you have in stock, or pre-order items buyers can request from you."
              : "Try a different search or filter."}
          </p>
          {total === 0 && (
            <Link href="/seller/products/new" className={buttonVariants()}>
              <Plus aria-hidden /> Add product
            </Link>
          )}
        </Card>
      ) : (
        <Card className="divide-border divide-y overflow-hidden">
          {items.map((p) => (
            <div key={p.id} className="flex items-center gap-3 p-3 sm:p-4">
              <input
                type="checkbox"
                aria-label={`Select ${p.title}`}
                className="size-4 accent-[var(--primary)]"
                checked={selected.has(p.id)}
                onChange={() => toggle(p.id)}
              />
              {/* The title next to it is the same link: skip this one for keyboards and readers. */}
              <Link
                href={`/seller/products/${p.id}`}
                className="shrink-0"
                tabIndex={-1}
                aria-hidden
              >
                {p.thumb_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- API-served thumbnail
                  <img
                    src={p.thumb_url}
                    alt=""
                    className="border-border size-14 rounded-md border object-cover"
                  />
                ) : (
                  <span className="bg-surface-muted text-muted flex size-14 items-center justify-center rounded-md">
                    <ImageOff className="size-5" aria-hidden />
                  </span>
                )}
              </Link>
              <div className="min-w-0 flex-1">
                <Link
                  href={`/seller/products/${p.id}`}
                  className="line-clamp-1 font-medium hover:underline"
                >
                  {p.title}
                </Link>
                <div className="mt-1 flex flex-wrap items-center gap-1.5">
                  <StatusBadge status={p.status} />
                  <TypeBadges fulfilment={p.fulfilment_type} negotiable={p.is_negotiable} />
                </div>
              </div>
              <div className="hidden text-right sm:block">
                <p className="font-medium tabular-nums">
                  {formatNairaRange(p.price_min, p.price_max)}
                </p>
                <p className={cn("text-xs", p.total_stock === 0 ? "text-danger" : "text-muted")}>
                  {p.total_stock == null
                    ? "Made to order"
                    : p.total_stock === 0
                      ? "Out of stock"
                      : `${p.total_stock} in stock`}
                </p>
              </div>
              <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>
                <Tags aria-hidden />
                <span className="sr-only sm:not-sr-only">Price</span>
              </Button>
            </div>
          ))}
        </Card>
      )}

      {sharing && (
        <BulkShareDialog
          productIds={selectedItems.map((p) => p.id)}
          onClose={() => setSharing(false)}
        />
      )}
      {editing && <QuickEditDialog product={editing} onClose={() => setEditing(null)} />}
      {bulkOpen && (
        <BulkPriceDialog
          products={selectedItems}
          onClose={() => {
            setBulkOpen(false);
            setSelected(new Set());
          }}
        />
      )}
    </div>
  );
}
