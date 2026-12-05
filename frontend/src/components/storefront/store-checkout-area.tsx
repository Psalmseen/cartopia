"use client";

import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";
import { MergeCart } from "@/components/cart/cart-link";
import { StoreWide } from "@/components/storefront/store-page";

/** Checkout and the payment result, inside the store's frame. Signed-out shoppers are sent to
 *  the store's own sign-in and come back. */
export function StoreCheckoutArea({ children }: { children: ReactNode }) {
  return (
    <RequireAuth>
      {() => (
        <StoreWide>
          <MergeCart />
          {children}
        </StoreWide>
      )}
    </RequireAuth>
  );
}
