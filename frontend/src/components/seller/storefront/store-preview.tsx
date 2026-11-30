"use client";

import { Monitor, Smartphone } from "lucide-react";
import { useState } from "react";

import { StoreFrame } from "@/components/storefront/store-frame";
import { StoreHome, StoreProductGrid } from "@/components/storefront/store-home";
import { StoreSections, type ResolvedSection } from "@/components/storefront/store-sections";
import { useSellerProducts } from "@/lib/catalog";
import { formatNaira } from "@/lib/money";
import type { StoreView } from "@/lib/storefront-types";
import { cn } from "@/lib/utils";

/** Live preview of the unsaved store, using the real storefront components. Links are inert.
 *  `sections` is the premium layout; without it the standard one is shown. */
export function StorePreview({
  store,
  sections,
}: {
  store: StoreView;
  sections?: ResolvedSection[] | null;
}) {
  const [device, setDevice] = useState<"mobile" | "desktop">("mobile");
  const { data } = useSellerProducts(null, "");
  const products = (data?.items ?? []).filter((p) => p.status !== "archived").slice(0, 4);

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <p className="text-sm font-semibold">Preview</p>
        <div role="radiogroup" aria-label="Preview size" className="flex gap-1">
          {(
            [
              ["mobile", Smartphone, "Phone"],
              ["desktop", Monitor, "Desktop"],
            ] as const
          ).map(([value, Icon, label]) => (
            <button
              key={value}
              role="radio"
              aria-checked={device === value}
              onClick={() => setDevice(value)}
              className={cn(
                "flex items-center gap-1 rounded-md px-2.5 py-1.5 text-xs font-medium",
                device === value ? "bg-primary text-primary-foreground" : "text-muted",
              )}
            >
              <Icon className="size-3.5" aria-hidden /> {label}
            </button>
          ))}
        </div>
      </div>
      <div className="border-border bg-surface-muted overflow-x-auto rounded-xl border p-2">
        <div
          data-testid="store-preview"
          inert
          className={cn(
            "border-border mx-auto h-[70vh] overflow-y-auto rounded-lg border",
            device === "mobile" ? "w-[min(100%,375px)]" : "w-[960px]",
          )}
          style={device === "desktop" ? { zoom: 0.55 } : undefined}
        >
          <StoreFrame store={store} preview>
            {sections ? (
              <StoreSections store={store} sections={sections} preview />
            ) : (
              <StoreHome
                store={store}
                products={
                  <StoreProductGrid>
                    {(products.length ? products : [null, null]).map((p, i) => (
                      <div
                        key={p?.id ?? i}
                        className="border-border bg-surface overflow-hidden rounded-lg border"
                      >
                        <div className="bg-surface-muted aspect-square">
                          {p?.thumb_url && (
                            // eslint-disable-next-line @next/next/no-img-element -- thumbnail
                            <img src={p.thumb_url} alt="" className="size-full object-cover" />
                          )}
                        </div>
                        <div className="p-3">
                          <p className="line-clamp-2 text-sm font-medium">
                            {p?.title ?? "Your product"}
                          </p>
                          <p className="font-semibold">{p ? formatNaira(p.price_min) : "₦0"}</p>
                        </div>
                      </div>
                    ))}
                  </StoreProductGrid>
                }
              />
            )}
          </StoreFrame>
        </div>
      </div>
    </div>
  );
}
