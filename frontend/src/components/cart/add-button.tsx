"use client";

import { Check, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { useCart, useCartActions } from "@/lib/cart";
import { useHostStore } from "@/lib/host-store";
import type { Schemas } from "@/lib/api/client";
import { marketplaceUrl } from "@/lib/storefront-host";
import { track } from "@/lib/track";

type Variant = Schemas["PublicVariant"];
type Props = {
  productId: string;
  productSlug: string;
  variant: Variant | undefined;
  storefront?: string;
};

export function AddToCartButton(props: Props) {
  const { variant, storefront, productId, productSlug } = props;
  const hostStore = useHostStore();
  if (!variant || !variant.in_stock) {
    return (
      <Button size="lg" disabled>
        <ShoppingCart aria-hidden /> {variant ? "Out of stock" : "Choose an option"}
      </Button>
    );
  }
  if (storefront) {
    // On a store's own subdomain the cart is right here; a seller's own domain sends the buyer to
    // the marketplace, where they are signed in.
    const query = new URLSearchParams({
      store: storefront,
      product: productSlug,
      variant: variant.id,
    });
    return (
      <a
        href={hostStore ? `/cart/add?${query}` : marketplaceUrl(`/cart/add?${query}`)}
        className={buttonVariants({ size: "lg" })}
      >
        <ShoppingCart aria-hidden /> Add to cart
      </a>
    );
  }
  return <MarketplaceAdd key={variant.id} productId={productId} variant={variant} />;
}

function MarketplaceAdd({ productId, variant }: { productId: string; variant: Variant }) {
  const { data: me } = useMe();
  const { data: cart } = useCart();
  const { set } = useCartActions();
  const [added, setAdded] = useState(false);
  const current =
    cart?.groups.flatMap((g) => g.lines).find((l) => l.variant_id === variant.id)?.quantity ?? 0;

  return (
    <div className="flex flex-col gap-2">
      <Button
        size="lg"
        loading={set.isPending}
        onClick={() =>
          set.mutate(
            { variant_id: variant.id, quantity: current + 1, price: variant.price },
            {
              onSuccess: () => {
                setAdded(true);
                // A signed-in cart is recorded by the server.
                if (!me) track({ type: "add_to_cart", product_id: productId });
              },
            },
          )
        }
      >
        <ShoppingCart aria-hidden /> Add to cart
      </Button>
      <p role="status" className="min-h-5 text-sm">
        {set.error ? (
          <span className="text-danger">{messageOf(set.error)}</span>
        ) : added ? (
          <span className="flex items-center gap-1.5">
            <Check className="text-success size-4" aria-hidden /> Added.{" "}
            <Link href="/cart" className="text-primary font-semibold underline">
              View cart ({current})
            </Link>
          </span>
        ) : null}
      </p>
    </div>
  );
}
