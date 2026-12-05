"use client";

import { AlertTriangle, Minus, Plus, ShoppingCart, Store, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";

import { RecommendationRails } from "@/components/recommendations/recommendation-rails";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { useCart, useCartActions, type CartLine } from "@/lib/cart";
import { formatNaira } from "@/lib/money";
import { useRecommendations } from "@/lib/recommendations";
import { useHostStore } from "@/lib/host-store";
import { storefrontUrl } from "@/lib/storefront-host";

function Line({ line, actions }: { line: CartLine; actions: ReturnType<typeof useCartActions> }) {
  const max = Math.min(line.stock ?? 100, 100);
  const change = (quantity: number) =>
    actions.set.mutate({ variant_id: line.variant_id, quantity, price: line.unit_price });
  return (
    <li className="flex gap-3 p-3 sm:p-4">
      {line.thumb_url ? (
        // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
        <img src={line.thumb_url} alt="" className="size-20 rounded-md object-cover" />
      ) : (
        <span className="bg-surface-muted size-20 rounded-md" />
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <Link href={`/products/${line.product_slug}`} className="line-clamp-2 text-sm font-medium">
          {line.title}
        </Link>
        {line.variant_label !== "Default" && (
          <p className="text-muted text-xs">{line.variant_label}</p>
        )}
        <p className="text-sm font-semibold tabular-nums">
          {formatNaira(line.unit_price)}
          {line.previous_price != null && (
            <span className="text-muted ml-2 font-normal line-through">
              {formatNaira(line.previous_price)}
            </span>
          )}
        </p>
        {line.previous_price != null && (
          <p className="text-warning text-xs font-medium">
            Price changed from {formatNaira(line.previous_price)} to {formatNaira(line.unit_price)}
          </p>
        )}
        {line.problem && (
          <p className="text-danger flex items-center gap-1 text-xs font-medium">
            <AlertTriangle className="size-3.5" aria-hidden /> {line.problem}
          </p>
        )}
        <div className="mt-1 flex items-center gap-2">
          <div className="border-border flex items-center rounded-md border">
            <button
              aria-label={`Fewer ${line.title}`}
              disabled={line.quantity <= 1 || actions.set.isPending}
              onClick={() => change(Math.min(line.quantity - 1, Math.max(max, 1)))}
              className="p-2 disabled:opacity-40"
            >
              <Minus className="size-3.5" />
            </button>
            <span aria-label="Quantity" className="w-8 text-center text-sm tabular-nums">
              {line.quantity}
            </span>
            <button
              aria-label={`More ${line.title}`}
              disabled={line.quantity >= max || actions.set.isPending}
              onClick={() => change(line.quantity + 1)}
              className="p-2 disabled:opacity-40"
            >
              <Plus className="size-3.5" />
            </button>
          </div>
          <Button
            size="sm"
            variant="ghost"
            aria-label={`Remove ${line.title}`}
            onClick={() => actions.remove.mutate(line.variant_id)}
          >
            <Trash2 aria-hidden /> Remove
          </Button>
        </div>
      </div>
    </li>
  );
}

export function CartPage() {
  const hostStore = useHostStore();
  const store = useSearchParams().get("store") ?? hostStore ?? undefined;
  const { data: cart, error } = useCart(store);
  const { data: me } = useMe();
  const actions = useCartActions(store);
  const inCart = cart?.groups.flatMap((g) => g.lines.map((l) => l.product_id)) ?? [];
  const suggested = useRecommendations("cart", {
    products: [...new Set(inCart)].sort().slice(0, 20),
    store,
  });
  const actionError = actions.set.error ?? actions.remove.error ?? actions.acknowledge.error;

  if (error)
    return (
      <Alert tone="danger" className="m-4">
        {messageOf(error)}
      </Alert>
    );
  if (!cart) return <PageSpinner />;

  const checkoutPath = `/checkout${store ? `?store=${store}` : ""}`;
  const checkoutHref = me ? checkoutPath : `/login?next=${encodeURIComponent(checkoutPath)}`;

  if (!cart.groups.length) {
    return (
      <div className="flex flex-col items-center gap-3 px-6 py-20 text-center">
        <ShoppingCart className="text-muted size-10" aria-hidden />
        <h1 className="text-xl font-semibold">Your cart is empty</h1>
        {store ? (
          <a href={storefrontUrl(store)} className={buttonVariants()}>
            Back to the store
          </a>
        ) : (
          <Link href="/search" className={buttonVariants()}>
            Start shopping
          </Link>
        )}
      </div>
    );
  }

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4 px-4 py-6">
      <h1 className="text-2xl font-bold tracking-tight">Your cart</h1>
      {actionError && <Alert tone="danger">{messageOf(actionError)}</Alert>}
      {cart.needs_price_confirmation && (
        <Alert tone="warning" title="Some prices changed since you added them">
          <Button
            size="sm"
            className="mt-1"
            loading={actions.acknowledge.isPending}
            onClick={() => actions.acknowledge.mutate(cart)}
          >
            Accept new prices
          </Button>
        </Alert>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[1fr_18rem]">
        <div className="flex flex-col gap-4">
          {cart.groups.map((g) => (
            <Card key={g.seller.slug} className="overflow-hidden">
              <div className="border-border flex items-center gap-2 border-b px-4 py-2.5 text-sm">
                <Store className="text-primary size-4" aria-hidden />
                <a href={storefrontUrl(g.seller.slug)} className="font-semibold hover:underline">
                  {g.seller.name}
                </a>
                <span className="ml-auto tabular-nums">{formatNaira(g.subtotal)}</span>
              </div>
              <ul className="divide-border divide-y">
                {g.lines.map((l) => (
                  <Line key={l.variant_id} line={l} actions={actions} />
                ))}
              </ul>
            </Card>
          ))}
        </div>
        <Card className="flex flex-col gap-3 p-4 lg:sticky lg:top-20">
          <div className="flex items-baseline justify-between">
            <span className="font-medium">Total</span>
            <span data-testid="cart-total" className="text-2xl font-bold tabular-nums">
              {formatNaira(cart.total)}
            </span>
          </div>
          <p className="text-muted text-xs">
            Delivery is arranged with each seller. Your payment is held until you receive your
            order.
          </p>
          {cart.can_checkout ? (
            <Link href={checkoutHref} className={buttonVariants({ size: "lg" })}>
              {me ? "Checkout" : "Sign in to checkout"}
            </Link>
          ) : (
            <>
              <Button size="lg" disabled>
                Checkout
              </Button>
              <p className="text-muted text-xs">Fix the items marked above to continue.</p>
            </>
          )}
        </Card>
      </div>
      <div className="mt-4 flex min-w-0 flex-col gap-8">
        <RecommendationRails rails={suggested.data?.rails} showStore={!store} />
      </div>
    </div>
  );
}
