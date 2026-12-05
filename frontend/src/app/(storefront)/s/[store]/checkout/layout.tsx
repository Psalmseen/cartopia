import type { Metadata } from "next";
import type { ReactNode } from "react";

import { StoreCheckoutArea } from "@/components/storefront/store-checkout-area";

export const metadata: Metadata = { title: "Checkout", robots: { index: false } };

export default function StoreCheckoutLayout({ children }: { children: ReactNode }) {
  return <StoreCheckoutArea>{children}</StoreCheckoutArea>;
}
