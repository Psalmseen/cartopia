"use client";

import { ProductRail } from "@/components/market/product-rail";
import { useProductSearch, useRecentlyViewed } from "@/lib/marketplace";

export function HomeRails() {
  const recent = useRecentlyViewed();
  const forYou = useProductSearch({ sort: "recommended", limit: 12 });
  const trending = useProductSearch({ sort: "popular", limit: 12 });
  const preorder = useProductSearch({ fulfilment: "on_request", sort: "popular", limit: 12 });
  const fresh = useProductSearch({ sort: "newest", limit: 12 });

  return (
    <div className="flex flex-col gap-8">
      <ProductRail title="Recently viewed" products={recent.data} />
      {forYou.data?.personalized && (
        <ProductRail
          title="Picked for you"
          subtitle="Based on what you've been browsing"
          products={forYou.data.items}
          href="/search"
        />
      )}
      <ProductRail
        title="Trending now"
        products={trending.data?.items}
        loading={trending.isPending}
        href="/search?sort=popular"
      />
      <ProductRail
        title="Pre-order from trusted sellers"
        subtitle="Request it, the seller confirms the price, then you pay"
        products={preorder.data?.items}
        loading={preorder.isPending}
        href="/search?fulfilment=on_request"
      />
      <ProductRail
        title="New arrivals"
        products={fresh.data?.items}
        loading={fresh.isPending}
        href="/search?sort=newest"
      />
    </div>
  );
}
