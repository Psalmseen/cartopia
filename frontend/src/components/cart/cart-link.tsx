"use client";

import { useQueryClient } from "@tanstack/react-query";
import { ShoppingCart } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { CountBadge } from "@/components/ui/count-badge";
import { useMe } from "@/lib/auth";
import { cartKey, mergeGuestCart, useCart } from "@/lib/cart";

/** Moves a visitor's browser cart into their account once they're signed in. */
function useMergeOnSignIn() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const merged = useRef<string | null>(null);
  useEffect(() => {
    if (!me || merged.current === me.id) return;
    merged.current = me.id;
    mergeGuestCart()
      .then((did) => {
        if (did) qc.invalidateQueries({ queryKey: cartKey });
      })
      .catch(() => {
        merged.current = null; // try again on the next page
      });
  }, [me, qc]);
}

/** For pages without the header (branded cart and checkout). */
export function MergeCart() {
  useMergeOnSignIn();
  return null;
}

/** Header cart with a live count. */
export function CartLink() {
  const { data: cart } = useCart();
  useMergeOnSignIn();
  const count = cart?.item_count ?? 0;
  return (
    <Link
      href="/cart"
      aria-label={count ? `Cart, ${count} item${count === 1 ? "" : "s"}` : "Cart"}
      className="hover:bg-surface-muted relative rounded-full p-2"
    >
      <ShoppingCart className="size-5" aria-hidden />
      <CountBadge count={count} className="absolute -top-0.5 -right-0.5" />
    </Link>
  );
}
