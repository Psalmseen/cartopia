import { Suspense } from "react";

import { BuyerTabBar } from "@/components/layout/buyer-tab-bar";
import { ShopHeader } from "@/components/layout/shop-header";

export default function ShopLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <ShopHeader />
      <main className="pb-tabbar flex-1">{children}</main>
      {/* Reads the URL to highlight the active tab, so it streams in after the static shell. */}
      <Suspense>
        <BuyerTabBar />
      </Suspense>
    </>
  );
}
