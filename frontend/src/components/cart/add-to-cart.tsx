"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { useHostStore } from "@/lib/host-store";
import { useCartActions } from "@/lib/cart";

/** Where a storefront's "Add to cart" lands: add the item here, then show the branded cart. */
export function AddFromStore() {
  const router = useRouter();
  const params = useSearchParams();
  const { isPending } = useMe();
  const hostStore = useHostStore();
  const store = params.get("store") ?? hostStore ?? undefined;
  const slug = params.get("product");
  const variantId = params.get("variant");
  const { set } = useCartActions(store);
  const [error, setError] = useState<string | null>(null);
  const done = useRef(false);

  useEffect(() => {
    if (isPending || done.current || !slug || !variantId) return;
    done.current = true;
    (async () => {
      try {
        const product = await unwrap(
          api.GET("/api/v1/products/{slug}", { params: { path: { slug } } }),
        );
        const variant = product.variants.find((v) => v.id === variantId);
        if (!variant) throw new Error("That option is no longer available.");
        // Quantity 1, not "one more": reloading this link can't pile up items.
        await set.mutateAsync({ variant_id: variantId, quantity: 1, price: variant.price });
        router.replace(`/cart${store ? `?store=${store}` : ""}`);
      } catch (e) {
        setError(messageOf(e));
      }
    })();
  }, [isPending, slug, variantId, store, router, set]);

  if (error || !slug || !variantId) {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-4 py-16">
        <Alert tone="danger">{error ?? "Choose an item to add."}</Alert>
        <a href={`/cart${store ? `?store=${store}` : ""}`} className={buttonVariants()}>
          View cart
        </a>
      </div>
    );
  }
  return <PageSpinner />;
}
