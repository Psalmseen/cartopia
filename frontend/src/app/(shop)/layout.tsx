import { Suspense } from "react";

import { BuyerTabBar } from "@/components/layout/buyer-tab-bar";
import { SiteFooter } from "@/components/layout/site-footer";
import { ShopHeader } from "@/components/layout/shop-header";

export default function ShopLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <ShopHeader />
      <main className="flex-1">{children}</main>
      <SiteFooter />
      {/* Reads the URL to highlight the active tab, so it streams in after the static shell. */}
      <Suspense>
        <BuyerTabBar />
      </Suspense>
    </>
  );
}
