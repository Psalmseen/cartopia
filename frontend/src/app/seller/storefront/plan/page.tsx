"use client";

import { Check } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { useBilling, useSubscription, type Billing } from "@/lib/storefront";

const day = new Intl.DateTimeFormat("en-NG", { day: "numeric", month: "long", year: "numeric" });
const on = (iso: string | null | undefined) => (iso ? day.format(new Date(iso)) : "");

export default function PlanPage() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Plan />
    </Suspense>
  );
}

function Plan() {
  const { data, error } = useBilling();
  const actions = useSubscription();
  const [cancelling, setCancelling] = useState(false);
  // The payment page sends the seller back here with ?reference=.
  const reference = useSearchParams().get("reference");
  const confirmed = useRef(false);
  const { mutate: confirm } = actions.confirm;
  useEffect(() => {
    if (reference && !confirmed.current) {
      confirmed.current = true;
      confirm(reference);
    }
  }, [reference, confirm]);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data || actions.confirm.isPending) return <PageSpinner />;
  const failed = Object.values(actions).find((a) => a.error)?.error;
  const unpaid = reference && actions.confirm.isSuccess && !data.premium;

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Plan &amp; billing</h1>
      {failed && <Alert tone="danger">{messageOf(failed)}</Alert>}
      {unpaid && (
        <Alert tone="warning">
          We haven&apos;t received that payment. If you were charged, this page will update in a few
          minutes.
        </Alert>
      )}
      <Current data={data} actions={actions} onCancel={() => setCancelling(true)} />
      {data.charges.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Payments</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-border divide-y text-sm">
              {data.charges.map((c) => (
                <li key={c.reference} className="flex justify-between gap-3 py-2">
                  <span>{on(c.paid_at)}</span>
                  <span className="font-medium tabular-nums">{formatNaira(c.amount)}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      <Dialog
        open={cancelling}
        onClose={() => setCancelling(false)}
        title="Cancel Premium?"
        description={
          data.subscription?.status === "past_due"
            ? "Your last payment failed, so Premium switches off now."
            : `You keep Premium until ${on(data.subscription?.current_period_end)}, and won't be charged again. After that your store shows the standard layout; your own domain sends visitors to your Cartopia address for 30 days.`
        }
      >
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setCancelling(false)}>
            Keep Premium
          </Button>
          <Button
            variant="danger"
            loading={actions.cancel.isPending}
            onClick={() =>
              actions.cancel.mutate(undefined, { onSettled: () => setCancelling(false) })
            }
          >
            Cancel subscription
          </Button>
        </div>
      </Dialog>
    </div>
  );
}

function Current({
  data,
  actions,
  onCancel,
}: {
  data: Billing;
  actions: ReturnType<typeof useSubscription>;
  onCancel: () => void;
}) {
  const sub = data.subscription;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Premium storefront
          {data.premium && <Badge tone="success">On</Badge>}
          {sub?.status === "past_due" && <Badge tone="warning">Payment failed</Badge>}
          {sub?.status === "non_renewing" && <Badge tone="neutral">Cancelled</Badge>}
        </CardTitle>
        <CardDescription>
          {formatNaira(sub?.amount ?? data.price)} a month, charged to your card.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col items-start gap-4">
        <ul className="flex flex-col gap-1.5 text-sm">
          {[
            "Arrange your own page sections: featured products, collections, reviews, questions",
            "Your own domain, such as shop.yourname.com, with a secure certificate",
            "Everything on the free plan stays: your Cartopia address, brand colours and chat",
          ].map((line) => (
            <li key={line} className="flex items-start gap-2">
              <Check className="text-success mt-0.5 size-4 shrink-0" aria-hidden /> {line}
            </li>
          ))}
        </ul>
        {sub?.status === "active" && (
          <p className="text-sm">Renews on {on(sub.current_period_end)}.</p>
        )}
        {sub?.status === "non_renewing" && (
          <p className="text-sm">Premium stays on until {on(data.premium_until)}.</p>
        )}
        {sub?.status === "past_due" && (
          <Alert tone="warning" title="We couldn't charge your card">
            {data.premium
              ? `Update it before ${on(data.premium_until)} to keep Premium.`
              : "Premium is off until a payment goes through."}
          </Alert>
        )}
        {!data.verified && (
          <Alert tone="info">Premium opens once your seller verification is approved.</Alert>
        )}
        <div className="flex flex-wrap gap-2">
          {!sub && (
            <Button
              disabled={!data.verified}
              loading={actions.subscribe.isPending || actions.subscribe.isSuccess}
              onClick={() => actions.subscribe.mutate()}
            >
              Get Premium for {formatNaira(data.price)} a month
            </Button>
          )}
          {sub?.status === "non_renewing" && (
            <Button loading={actions.resume.isPending} onClick={() => actions.resume.mutate()}>
              Resume subscription
            </Button>
          )}
          {sub?.status === "past_due" && (
            <Button loading={actions.card.isPending} onClick={() => actions.card.mutate()}>
              Update card
            </Button>
          )}
          {(sub?.status === "active" || sub?.status === "past_due") && (
            <Button variant="ghost" onClick={onCancel}>
              Cancel subscription
            </Button>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
