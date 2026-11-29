import { Suspense } from "react";

import { AccountArea } from "@/components/account/account-area";
import { BuyerTabBar } from "@/components/layout/buyer-tab-bar";
import { ShopHeader } from "@/components/layout/shop-header";

/**
 * Signed-in buyer area. Lives outside the (shop) route group: nesting this client-gated layout
 * under (shop)'s streaming boundaries left a hard-loaded /account stuck on its spinner in
 * `next dev` (production was fine). Same shell, its own layout, like /seller.
 */
export default function AccountLayout({ children }: LayoutProps<"/account">) {
  return (
    <>
      <ShopHeader />
      <main className="pb-tabbar flex-1">
        <AccountArea>{children}</AccountArea>
      </main>
      <Suspense>
        <BuyerTabBar />
      </Suspense>
    </>
  );
}
