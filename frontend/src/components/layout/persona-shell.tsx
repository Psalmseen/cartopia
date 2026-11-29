"use client";

import { Suspense, type ReactNode } from "react";

import { BuyerTabBar } from "@/components/layout/buyer-tab-bar";
import { SellerShell } from "@/components/layout/seller-shell";
import { ShopHeader } from "@/components/layout/shop-header";
import { hasRole, type Me } from "@/lib/auth";
import { usePersona } from "@/lib/persona";

/** Pages shared by both personas (inbox, notifications) wear the shell of the active one. */
export function PersonaShell({ me, children }: { me: Me; children: ReactNode }) {
  const [persona] = usePersona();
  if (persona === "seller" && hasRole(me, "seller")) return <SellerShell>{children}</SellerShell>;
  return (
    <>
      <ShopHeader />
      <main className="pb-tabbar flex-1">{children}</main>
      <Suspense>
        <BuyerTabBar />
      </Suspense>
    </>
  );
}
