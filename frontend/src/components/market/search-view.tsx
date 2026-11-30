"use client";

import { ChevronLeft, ChevronRight, SearchX, SlidersHorizontal, Sparkles, X } from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { Filters } from "@/components/market/filters";
import { ProductCard, ProductCardSkeleton, ProductGrid } from "@/components/market/product-card";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Select } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { useCategories } from "@/lib/catalog";
import {
  filtersFromParams,
  paramsFromFilters,
  SORT_LABELS,
  useProductSearch,
  type SearchFilters,
  type SortOption,
} from "@/lib/marketplace";
import { formatNaira } from "@/lib/money";
import { track } from "@/lib/track";

/** Results + facets driven entirely by the URL, so every filtered view is shareable. */
export function SearchView({
  title,
  fixedCategory,
  categoryLinks,
  fixedStore,
}: {
  title?: string;
  fixedCategory?: string;
  categoryLinks?: { label: string; value: string }[];
  /** Set on a storefront: results are limited to this store. */
  fixedStore?: string;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const filters = useMemo(() => {
    const f = filtersFromParams(new URLSearchParams(sp.toString()));
    if (fixedCategory && !f.category) f.category = fixedCategory;
    if (fixedStore) f.store = fixedStore;
    return f;
  }, [sp, fixedCategory, fixedStore]);
  const { data, isPending, isFetching, error } = useProductSearch(filters);
  const { data: tree } = useCategories();
  const categoryNames = useMemo(() => {
    const names: Record<string, string> = {};
    tree?.forEach((d) => {
      names[d.slug] = d.name;
      d.children?.forEach((c) => (names[c.slug] = c.name));
    });
    return names;
  }, [tree]);
  const [sheetOpen, setSheetOpen] = useState(false);

  const apply = (next: SearchFilters) => {
    const params = paramsFromFilters(next);
    if (fixedCategory && next.category === fixedCategory) params.delete("category");
    if (fixedStore) params.delete("store"); // implied by the store's own address
    const qs = params.toString();
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    setSheetOpen(false);
  };

  // Record each distinct search once (plan §5.2 footprint).
  const q = filters.q;
  const total = data?.total;
  useEffect(() => {
    if (q && total != null) track({ type: "search", query: q, properties: { results: total } });
  }, [q, total]);

  const counts = new Map((data?.facets.categories ?? []).map((c) => [c.value, c.count]));
  const links = fixedStore
    ? data?.facets.categories
    : categoryLinks?.map((c) => ({ ...c, count: counts.get(c.value) ?? 0 }));
  const chips = activeChips(
    fixedStore ? { ...filters, store: undefined } : filters,
    fixedCategory,
    categoryNames,
  );
  const sortOptions = (Object.keys(SORT_LABELS) as SortOption[]).filter(
    (s) => s !== "relevance" || q,
  );

  const filterPanel = (
    <Filters
      key={JSON.stringify(filters)}
      filters={filters}
      facets={data?.facets}
      onChange={apply}
      categoryLinks={links}
      hideLocation={!!fixedStore}
    />
  );

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 py-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            {q ? (
              <>Results for &ldquo;{q}&rdquo;</>
            ) : !fixedStore && filters.store && data?.items[0]?.store_slug === filters.store ? (
              data.items[0].store_name
            ) : (
              (title ?? "All products")
            )}
          </h1>
          {data && (
            <p className="text-muted text-sm" aria-live="polite">
              {data.total.toLocaleString()} product{data.total === 1 ? "" : "s"}
              {data.personalized && (
                <span className="text-primary ml-2 inline-flex items-center gap-1">
                  <Sparkles className="size-3.5" aria-hidden /> Sorted for you
                </span>
              )}
            </p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            className="lg:hidden"
            onClick={() => setSheetOpen(true)}
          >
            <SlidersHorizontal aria-hidden /> Filters{chips.length ? ` (${chips.length})` : ""}
          </Button>
          <Select
            aria-label="Sort by"
            className="h-9 w-auto text-sm"
            value={data?.sort ?? filters.sort ?? (q ? "relevance" : "recommended")}
            onChange={(e) =>
              apply({ ...filters, sort: e.target.value as SortOption, page: undefined })
            }
          >
            {sortOptions.map((s) => (
              <option key={s} value={s}>
                {SORT_LABELS[s]}
              </option>
            ))}
          </Select>
        </div>
      </div>

      {chips.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {chips.map((c) => (
            <button
              key={c.label}
              onClick={() => apply(c.remove)}
              className="border-border bg-surface hover:bg-surface-muted inline-flex items-center gap-1 rounded-full border px-3 py-1 text-xs font-medium"
            >
              {c.label} <X className="size-3.5" aria-label="Remove filter" />
            </button>
          ))}
          <button
            onClick={() =>
              apply({
                q: filters.q,
                sort: filters.sort,
                category: fixedCategory,
                store: filters.store,
              })
            }
            className="text-primary text-xs font-medium hover:underline"
          >
            Clear all
          </button>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[15rem_1fr]">
        <aside className="hidden lg:block" aria-label="Filters">
          {filterPanel}
        </aside>
        <div className="flex flex-col gap-5">
          {error && <Alert tone="danger">{messageOf(error)}</Alert>}
          {/* Product names are third-level headings; this sits between them and the title. */}
          {(isPending || !!data?.items.length) && <h2 className="sr-only">Products</h2>}
          {isPending ? (
            <ProductGrid>
              {Array.from({ length: 8 }).map((_, i) => (
                <ProductCardSkeleton key={i} />
              ))}
            </ProductGrid>
          ) : data && data.items.length === 0 ? (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <SearchX className="text-muted size-10" aria-hidden />
              <h2 className="text-lg font-semibold">No products found</h2>
              <p className="text-muted max-w-sm text-sm">
                Try fewer words, check the spelling, or remove some filters.
              </p>
              {chips.length > 0 && (
                <Button
                  variant="secondary"
                  onClick={() => apply({ q: filters.q, category: fixedCategory })}
                >
                  Clear filters
                </Button>
              )}
            </div>
          ) : (
            <div className={isFetching ? "opacity-60 transition-opacity" : undefined}>
              <ProductGrid>
                {data?.items.map((p, i) => (
                  <ProductCard key={p.id} product={p} showStore={!fixedStore} priority={i < 2} />
                ))}
              </ProductGrid>
            </div>
          )}
          {data && data.pages > 1 && (
            <nav aria-label="Pages" className="flex items-center justify-center gap-3">
              <Button
                variant="secondary"
                size="sm"
                disabled={data.page <= 1}
                onClick={() => apply({ ...filters, page: data.page - 1 })}
              >
                <ChevronLeft aria-hidden /> Previous
              </Button>
              <span className="text-muted text-sm">
                Page {data.page} of {data.pages}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={data.page >= data.pages}
                onClick={() => apply({ ...filters, page: data.page + 1 })}
              >
                Next <ChevronRight aria-hidden />
              </Button>
            </nav>
          )}
        </div>
      </div>

      <Dialog
        open={sheetOpen}
        onClose={() => setSheetOpen(false)}
        title="Filters"
        className="max-h-[85dvh] overflow-y-auto"
      >
        {filterPanel}
      </Dialog>
    </div>
  );
}

function activeChips(
  f: SearchFilters,
  fixedCategory: string | undefined,
  categoryNames: Record<string, string>,
) {
  const chips: { label: string; remove: SearchFilters }[] = [];
  const without = (patch: Partial<SearchFilters>) => ({ ...f, ...patch, page: undefined });
  if (f.store) chips.push({ label: `Store: ${f.store}`, remove: without({ store: undefined }) });
  if (f.category && f.category !== fixedCategory) {
    chips.push({
      label: categoryNames[f.category] ?? "Category",
      remove: without({ category: fixedCategory }),
    });
  }
  if (f.min_price != null || f.max_price != null) {
    const label =
      f.min_price != null && f.max_price != null
        ? `${formatNaira(f.min_price)} – ${formatNaira(f.max_price)}`
        : f.min_price != null
          ? `From ${formatNaira(f.min_price)}`
          : `Up to ${formatNaira(f.max_price)}`;
    chips.push({ label, remove: without({ min_price: undefined, max_price: undefined }) });
  }
  if (f.fulfilment) {
    chips.push({
      label: f.fulfilment === "on_request" ? "Pre-order" : "In stock",
      remove: without({ fulfilment: undefined }),
    });
  }
  if (f.in_stock)
    chips.push({ label: "Hide out of stock", remove: without({ in_stock: undefined }) });
  if (f.negotiable) chips.push({ label: "Negotiable", remove: without({ negotiable: undefined }) });
  if (f.instalments) chips.push({ label: "Pay in 2", remove: without({ instalments: undefined }) });
  if (f.top_rated)
    chips.push({ label: "4 stars and up", remove: without({ top_rated: undefined }) });
  f.condition?.forEach((c) =>
    chips.push({
      label: c === "used" ? "Tokunbo" : c === "new" ? "Brand new" : "Refurbished",
      remove: without({ condition: f.condition!.filter((x) => x !== c) }),
    }),
  );
  f.state?.forEach((s) =>
    chips.push({ label: s, remove: without({ state: f.state!.filter((x) => x !== s) }) }),
  );
  return chips;
}
