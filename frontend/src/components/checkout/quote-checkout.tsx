"use client";

import { CheckoutNotice } from "@/components/layout/payments-notice";
import { Clock, Lock } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";

import { AddressPicker } from "@/components/checkout/address-picker";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { MoneyInput } from "@/components/ui/money-input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { checkoutQuote, firstPayment, useQuote, type Quote } from "@/lib/deals";
import { formatNaira } from "@/lib/money";
import { useAddresses } from "@/lib/orders";
import { deadline } from "@/lib/time";
import { cn } from "@/lib/utils";

const CLOSED: Record<string, string> = {
  expired: "This quote has expired. Ask the seller for a new one.",
  cancelled: "This quote is no longer open.",
  used: "You've already paid for this quote.",
  checkout: "You've started paying for this. Finish or cancel it from the order.",
};

export function QuoteCheckout({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: me } = useMe();
  const { data: quote, error, refetch } = useQuote(id);
  const { data: addresses } = useAddresses();

  if (error)
    return (
      <Alert tone="danger" className="m-4">
        {messageOf(error)}
      </Alert>
    );
  if (!quote || !addresses || !me) return <PageSpinner />;
  if (quote.status !== "active") {
    return (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 px-4 py-16 text-center">
        <Alert tone="warning">{CLOSED[quote.status]}</Alert>
        <Link
          href={
            quote.order_id ? `/account/orders/${quote.order_id}` : `/inbox/${quote.conversation_id}`
          }
          className={buttonVariants()}
        >
          {quote.order_id ? "View order" : "Back to the chat"}
        </Link>
      </div>
    );
  }
  return <Pay quote={quote} me={me} addresses={addresses} refresh={() => refetch()} />;
}

function Pay({
  quote,
  me,
  addresses,
  refresh,
}: {
  quote: Quote;
  me: { full_name: string; phone?: string | null };
  addresses: NonNullable<ReturnType<typeof useAddresses>["data"]>;
  refresh: () => void;
}) {
  const terms = quote.instalments;
  const [chosen, setChosen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [split, setSplit] = useState(false);
  // The first payment, in kobo: a chip sets it to a round percentage, the box to any amount in range.
  const [typed, setTyped] = useState<number | null>(null);
  const [percent, setPercent] = useState(60);
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const selected = chosen ?? addresses.find((a) => a.is_default)?.id ?? addresses[0]?.id ?? null;
  const lowest = terms ? firstPayment(quote.total, terms.min_percent) : 0;
  const highest = terms ? Math.floor((quote.total * terms.max_percent) / 100) : 0;
  const first = typed ?? firstPayment(quote.total, percent);
  const outOfRange = split && (first < lowest || first > highest);
  const now = split ? first : quote.total;
  const percents = terms
    ? Array.from(
        { length: Math.floor((terms.max_percent - terms.min_percent) / 5) + 1 },
        (_, i) => terms.min_percent + i * 5,
      )
    : [];

  const pay = async () => {
    if (!selected) return;
    setError(null);
    setPaying(true);
    try {
      const result = await checkoutQuote(quote.id, {
        address_id: selected,
        expected_total: quote.total,
        first_percent: split && typed === null ? percent : null,
        first_amount: split && typed !== null ? typed : null,
        expected_fee: split ? terms!.fee_amount : null,
      });
      window.location.assign(result.payment_url);
    } catch (e) {
      setError(messageOf(e));
      setPaying(false);
      refresh(); // the terms or the quote may have changed
    }
  };

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4 px-4 py-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Pay your quote</h1>
        <p className="text-muted flex items-center gap-1.5 text-sm">
          <Clock className="size-4" aria-hidden /> Price held until {deadline(quote.expires_at)}
        </p>
      </div>
      {error && <Alert tone="danger">{error}</Alert>}
      <div className="grid items-start gap-4 lg:grid-cols-[1fr_20rem]">
        <div className="flex flex-col gap-4">
          {terms && (
            <Card>
              <CardHeader>
                <CardTitle>How to pay</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3 text-sm">
                {[false, true].map((value) => (
                  <label
                    key={String(value)}
                    className={cn(
                      "flex cursor-pointer gap-3 rounded-md border p-3",
                      split === value ? "border-primary bg-primary-soft" : "border-border",
                    )}
                  >
                    <input
                      type="radio"
                      name="plan"
                      className="mt-1 accent-[var(--primary)]"
                      checked={split === value}
                      onChange={() => setSplit(value)}
                    />
                    <span>
                      <strong>{value ? "In two parts" : "All now"}</strong>
                      <span className="text-muted block">
                        {value
                          ? `Part now, the rest within ${terms.balance_due_days} days. The seller ships once it's all paid.`
                          : formatNaira(quote.total)}
                      </span>
                    </span>
                  </label>
                ))}
                {split && (
                  <>
                    <div
                      role="radiogroup"
                      aria-label="First payment"
                      className="flex flex-wrap gap-2"
                    >
                      {percents.map((p) => (
                        <button
                          key={p}
                          type="button"
                          role="radio"
                          aria-checked={typed === null && percent === p}
                          onClick={() => {
                            setPercent(p);
                            setTyped(null);
                          }}
                          className={cn(
                            "rounded-md border px-3 py-2 font-medium",
                            typed === null && percent === p
                              ? "border-primary bg-primary-soft text-primary-soft-foreground"
                              : "border-border",
                          )}
                        >
                          {p}% now
                        </button>
                      ))}
                    </div>
                    <div className="flex flex-col gap-1">
                      <label htmlFor="first-amount" className="font-medium">
                        Or pay another amount now
                      </label>
                      <MoneyInput
                        id="first-amount"
                        value={first}
                        onChange={setTyped}
                        aria-invalid={outOfRange}
                        aria-describedby="first-amount-hint"
                      />
                      <p
                        id="first-amount-hint"
                        className={cn("text-xs", outOfRange ? "text-danger" : "text-muted")}
                      >
                        Between {formatNaira(lowest)} and {formatNaira(highest)}
                      </p>
                    </div>
                    <dl className="bg-surface-muted flex flex-col gap-1 rounded-md p-3">
                      <div className="flex justify-between">
                        <dt>Now</dt>
                        <dd className="tabular-nums">{formatNaira(now)}</dd>
                      </div>
                      <div className="flex justify-between">
                        <dt>Within {terms.balance_due_days} days</dt>
                        <dd className="tabular-nums">{formatNaira(quote.total - now)}</dd>
                      </div>
                    </dl>
                    <label className="flex items-start gap-2">
                      <input
                        type="checkbox"
                        className="mt-0.5 size-4 accent-[var(--primary)]"
                        checked={agreed}
                        onChange={(e) => setAgreed(e.target.checked)}
                      />
                      <span>
                        I agree: if the balance isn&apos;t paid within {terms.grace_hours} hours of
                        the due date, or I cancel first, the order is cancelled and my payment is
                        refunded
                        {terms.fee_amount
                          ? ` less a ${formatNaira(terms.fee_amount)} (${terms.fee_percent}%) cancellation fee.`
                          : " in full."}
                      </span>
                    </label>
                  </>
                )}
              </CardContent>
            </Card>
          )}
          <CheckoutNotice />
          <Card>
            <CardHeader>
              <CardTitle>Delivery address</CardTitle>
            </CardHeader>
            <CardContent>
              <AddressPicker
                addresses={addresses}
                selected={selected}
                onSelect={setChosen}
                adding={adding}
                setAdding={setAdding}
                defaults={{ full_name: me.full_name, phone: me.phone }}
              />
            </CardContent>
          </Card>
        </div>

        <Card className="flex flex-col gap-3 p-4 lg:sticky lg:top-20">
          <h2 className="font-semibold">{quote.store_name}</h2>
          <p className="text-muted flex justify-between gap-2 text-sm">
            <span>
              {quote.quantity} × {quote.product.title}
              {quote.variant_label !== "Default" && ` (${quote.variant_label})`}
            </span>
            <span className="tabular-nums">{formatNaira(quote.total)}</span>
          </p>
          <div className="border-border flex justify-between border-t pt-3 text-lg font-bold">
            <span>Total</span>
            <span className="tabular-nums">{formatNaira(quote.total)}</span>
          </div>
          <Button
            size="lg"
            disabled={!selected || adding || (split && (!agreed || outOfRange))}
            loading={paying}
            onClick={pay}
          >
            <Lock aria-hidden /> Pay {formatNaira(now)}
          </Button>
          <p className="text-muted text-xs">
            {quote.preorder
              ? `A pre-order: the seller gets the item after you pay, in about ${quote.lead_time_days} days. Part of your payment may be released to them to buy it. If they can't get it in time, you can cancel for a full refund.`
              : "We hold your money until you confirm you've received your order."}
          </p>
        </Card>
      </div>
    </div>
  );
}
