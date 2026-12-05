"use client";

import { ShoppingCart } from "lucide-react";
import Link from "next/link";

import { CountBadge } from "@/components/ui/count-badge";
import { useCart } from "@/lib/cart";
import { useHostStore } from "@/lib/host-store";

/** The cart in a store's header, on its own subdomain. */
export function StoreCartLink() {
  const store = useHostStore();
  if (!store) return null;
  return <Cart store={store} />;
}

function Cart({ store }: { store: string }) {
  const { data: cart } = useCart(store);
  const count = cart?.item_count ?? 0;
  return (
    <Link
      href="/cart"
      aria-label={count ? `Cart, ${count} item${count === 1 ? "" : "s"}` : "Cart"}
      className="hover:bg-surface-muted relative rounded-md p-2"
    >
      <ShoppingCart className="size-5" aria-hidden />
      <CountBadge count={count} className="absolute -top-0.5 -right-0.5" />
    </Link>
  );
}
