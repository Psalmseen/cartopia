"use client";

import { Check, ShoppingCart } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Button, buttonVariants } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import { useCart, useCartActions } from "@/lib/cart";
import type { Schemas } from "@/lib/api/client";
import { marketplaceUrl } from "@/lib/storefront-host";

type Variant = Schemas["PublicVariant"];
type Props = { productSlug: string; variant: Variant | undefined; storefront?: string };

export function AddToCartButton(props: Props) {
  const { variant, storefront, productSlug } = props;
  if (!variant || !variant.in_stock) {
    return (
      <Button size="lg" disabled>
        <ShoppingCart aria-hidden /> {variant ? "Out of stock" : "Choose an option"}
      </Button>
    );
  }
  if (storefront) {
    // The cart lives on the marketplace, where the buyer is signed in.
    const query = new URLSearchParams({
      store: storefront,
      product: productSlug,
      variant: variant.id,
    });
    return (
      <a href={marketplaceUrl(`/cart/add?${query}`)} className={buttonVariants({ size: "lg" })}>
        <ShoppingCart aria-hidden /> Add to cart
      </a>
    );
  }
  return <MarketplaceAdd key={variant.id} variant={variant} />;
}

function MarketplaceAdd({ variant }: { variant: Variant }) {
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
            { onSuccess: () => setAdded(true) },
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
