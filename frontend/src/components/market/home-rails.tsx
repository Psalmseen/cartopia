"use client";

import Link from "next/link";

import { ProductRail } from "@/components/market/product-rail";
import { RecommendationRails } from "@/components/recommendations/recommendation-rails";
import { useMe } from "@/lib/auth";
import { useProductSearch, useRecentlyViewed } from "@/lib/marketplace";
import { useRecommendations } from "@/lib/recommendations";

export function HomeRails() {
  const { data: me } = useMe();
  const recommended = useRecommendations("home");
  const recent = useRecentlyViewed();
  const trending = useProductSearch({ sort: "popular", limit: 12 });
  const preorder = useProductSearch({ fulfilment: "on_request", sort: "popular", limit: 12 });
  const fresh = useProductSearch({ sort: "newest", limit: 12 });

  const rails = recommended.data?.rails ?? [];
  const forYou = rails.filter((r) => r.key === "for_you");
  const notes = me && {
    for_you: (
      <>
        {forYou[0]?.subtitle}.{" "}
        <Link href="/account/settings" className="text-primary underline">
          Manage
        </Link>
      </>
    ),
  };

  return (
    <div className="flex flex-col gap-8">
      <RecommendationRails rails={forYou} notes={notes || undefined} />
      <ProductRail title="Recently viewed" products={recent.data} />
      <RecommendationRails rails={rails.filter((r) => r.key !== "for_you")} />
      <ProductRail
        title="Trending now"
        priority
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
