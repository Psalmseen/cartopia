import type { Metadata } from "next";
import { Suspense } from "react";

import { CartPage } from "@/components/cart/cart-view";
import { MergeCart } from "@/components/cart/cart-link";
import { StoreWide } from "@/components/storefront/store-page";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = { title: "Cart", robots: { index: false } };

export default function StoreCartPage() {
  return (
    <StoreWide>
      <Suspense fallback={<PageSpinner />}>
        <MergeCart />
        <CartPage />
      </Suspense>
    </StoreWide>
  );
}
