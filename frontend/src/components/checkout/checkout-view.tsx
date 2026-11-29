"use client";

import { Lock, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { AddressForm } from "@/components/orders/address-form";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { useCart } from "@/lib/cart";
import { formatNaira } from "@/lib/money";
import { useAddresses } from "@/lib/orders";
import { cn } from "@/lib/utils";

export function CheckoutPage() {
  const store = useSearchParams().get("store") ?? undefined;
  const router = useRouter();
  const { data: me } = useMe();
  const { data: cart, refetch } = useCart(store);
  const { data: addresses } = useAddresses();
  const [chosen, setChosen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);

  if (!me || !cart || !addresses) return <PageSpinner />;
  const cartPath = `/cart${store ? `?store=${store}` : ""}`;
  if (!cart.groups.length || !cart.can_checkout) {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-4 py-16 text-center">
        <Alert tone="warning">
          {cart.groups.length ? "Review your cart before paying." : "Your cart is empty."}
        </Alert>
        <Link href={cartPath} className={buttonVariants()}>
          Back to cart
        </Link>
      </div>
    );
  }
  const selected = chosen ?? addresses.find((a) => a.is_default)?.id ?? addresses[0]?.id ?? null;

  const pay = async () => {
    if (!selected) return;
    setError(null);
    setPaying(true);
    try {
      const result = await unwrap(
        api.POST("/api/v1/checkout", {
          body: { address_id: selected, expected_total: cart.total, store_slug: store ?? null },
        }),
      );
      window.location.assign(result.payment_url); // the payment provider's page
    } catch (e) {
      setError(messageOf(e));
      setPaying(false);
      refetch(); // prices or stock may have moved
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4 px-4 py-6">
      <h1 className="text-2xl font-bold tracking-tight">Checkout</h1>
      {error && (
        <Alert tone="danger">
          {error}{" "}
          <button className="underline" onClick={() => router.push(cartPath)}>
            Review cart
          </button>
        </Alert>
      )}
      <div className="grid items-start gap-4 lg:grid-cols-[1fr_20rem]">
        <Card>
          <CardHeader>
            <CardTitle>Delivery address</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {addresses.map((a) => (
              <label
                key={a.id}
                className={cn(
                  "flex cursor-pointer gap-3 rounded-md border p-3 text-sm",
                  a.id === selected ? "border-primary bg-primary-soft" : "border-border",
                )}
              >
                <input
                  type="radio"
                  name="address"
                  className="mt-1 accent-[var(--primary)]"
                  checked={a.id === selected}
                  onChange={() => setChosen(a.id)}
                />
                <span>
                  <strong>{a.full_name}</strong> · {a.phone}
                  <span className="text-muted block">
                    {a.street}, {a.city}, {a.state}
                  </span>
                </span>
              </label>
            ))}
            {adding || !addresses.length ? (
              <AddressForm
                defaults={{ full_name: me.full_name, phone: me.phone }}
                onSaved={(a) => {
                  setChosen(a.id);
                  setAdding(false);
                }}
                onCancel={addresses.length ? () => setAdding(false) : undefined}
              />
            ) : (
              <Button
                variant="secondary"
                size="sm"
                className="self-start"
                onClick={() => setAdding(true)}
              >
                <Plus aria-hidden /> New address
              </Button>
            )}
          </CardContent>
        </Card>

        <Card className="flex flex-col gap-3 p-4 lg:sticky lg:top-20">
          <h2 className="font-semibold">Order summary</h2>
          {cart.groups.map((g) => (
            <div key={g.seller.slug} className="text-sm">
              <p className="font-medium">{g.seller.name}</p>
              {g.lines.map((l) => (
                <p key={l.variant_id} className="text-muted flex justify-between gap-2">
                  <span className="truncate">
                    {l.quantity} × {l.title}
                  </span>
                  <span className="tabular-nums">{formatNaira(l.line_total)}</span>
                </p>
              ))}
            </div>
          ))}
          <div className="border-border flex justify-between border-t pt-3 text-lg font-bold">
            <span>Total</span>
            <span className="tabular-nums">{formatNaira(cart.total)}</span>
          </div>
          <Button size="lg" disabled={!selected || adding} loading={paying} onClick={pay}>
            <Lock aria-hidden /> Pay {formatNaira(cart.total)}
          </Button>
          <p className="text-muted text-xs">
            You&apos;ll pay on a secure payment page. We hold your money until you confirm
            you&apos;ve received your order. Delivery is arranged with each seller.
          </p>
        </Card>
      </div>
    </div>
  );
}
