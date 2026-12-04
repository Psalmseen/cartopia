"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";

import { DisputeStatusBadge } from "@/components/disputes/dispute-list";
import { AddressBlock } from "@/components/orders/address-block";
import { OrderItemList } from "@/components/orders/item-list";
import { ReasonDialog } from "@/components/orders/reason-dialog";
import { OrderStatusBadge, Timeline } from "@/components/orders/status";
import { ReturnStatusBadge } from "@/components/returns/return-list";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { useSale, useSaleAction } from "@/lib/orders";
import { dayOf, shortWhen } from "@/lib/time";

const PAYOUT_TEXT: Record<string, string> = {
  awaiting_account: "waiting for your bank account",
  awaiting_manual: "being paid by our team",
  pending: "queued",
  processing: "on its way to your bank",
  success: "paid",
  failed: "failed: our team has been told",
  cancelled: "not sent",
};
const PAYOUT_KIND = { early: "Early release", final: "Payout", fee: "Cancellation fee" };

export function SaleDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: o, error } = useSale(id);
  const action = useSaleAction(id);
  const [dialog, setDialog] = useState<"ship" | "cancel" | null>(null);
  const [carrier, setCarrier] = useState("");
  const [tracking, setTracking] = useState("");

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!o) return <PageSpinner />;
  const can = (a: string) => o.actions.includes(a);
  const failure = action.error ? messageOf(action.error) : null;
  const close = () => {
    setDialog(null);
    action.reset();
  };

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <Link href="/seller/orders" className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> Orders
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">{o.number}</h1>
        <OrderStatusBadge status={o.status} />
      </div>
      {o.not_received_at && (
        <Alert tone="danger" title="The buyer says this hasn't arrived">
          {o.not_received_note} Your payout is on hold. Message the buyer and keep your proof of
          delivery.
        </Alert>
      )}
      {o.status === "cancelled" && <Alert tone="info">{o.cancel_reason}</Alert>}
      {failure && !dialog && <Alert tone="danger">{failure}</Alert>}
      {o.plan?.status === "partially_paid" && (
        <Alert tone="warning" title="Waiting for the balance">
          {formatNaira(o.plan.first_amount)} paid; {formatNaira(o.plan.balance_amount)} due by{" "}
          {dayOf(o.plan.due_at)}. Don&apos;t ship until it arrives. If it doesn&apos;t, you keep the{" "}
          {formatNaira(o.plan.fee_amount)} cancellation fee, less Cartopia&apos;s commission on it.
        </Alert>
      )}
      {o.disputes.map((d) => (
        <Link
          key={d.id}
          href={`/seller/disputes/${d.id}`}
          className="border-border bg-surface hover:bg-surface-muted flex items-center justify-between gap-2 rounded-md border p-3 text-sm"
        >
          <span className="font-medium">Problem report {d.reference}</span>
          <DisputeStatusBadge status={d.status} />
        </Link>
      ))}
      {o.returns.map((r) => (
        <Link
          key={r.id}
          href={`/seller/returns/${r.id}`}
          className="border-border bg-surface hover:bg-surface-muted flex items-center justify-between gap-2 rounded-md border p-3 text-sm"
        >
          <span className="font-medium">Return {r.reference}</span>
          <ReturnStatusBadge status={r.status} />
        </Link>
      ))}
      {o.status === "sourcing" && (
        <Alert tone="info" title={`Get this item by ${dayOf(o.source_by)}`}>
          Mark it bought once your supplier has been paid. After that date the buyer can cancel for
          a full refund.
        </Alert>
      )}

      <Card>
        <CardContent className="flex flex-col gap-4">
          <Timeline order={o} paidAt={o.paid_at} />
          <div className="flex flex-wrap gap-2">
            {can("sourced") && (
              <Button loading={action.isPending} onClick={() => action.mutate({ type: "sourced" })}>
                I&apos;ve bought the item
              </Button>
            )}
            {can("process") && (
              <Button loading={action.isPending} onClick={() => action.mutate({ type: "process" })}>
                Start preparing
              </Button>
            )}
            {can("ship") && (
              <Button
                variant={can("process") ? "secondary" : "primary"}
                onClick={() => setDialog("ship")}
              >
                Mark as shipped
              </Button>
            )}
            {can("cancel") && (
              <Button variant="ghost" className="text-danger" onClick={() => setDialog("cancel")}>
                Cancel order
              </Button>
            )}
            {o.status === "shipped" && (
              <p className="text-muted text-sm">
                Shipped {shortWhen(o.shipped_at)}. Waiting for the buyer to confirm delivery.
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardContent>
            <h2 className="mb-2 font-semibold">Deliver to</h2>
            <AddressBlock address={o.shipping_address} />
            {(o.carrier || o.tracking_number) && (
              <p className="text-muted mt-2 text-sm">
                {[o.carrier, o.tracking_number].filter(Boolean).join(" · ")}
              </p>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardContent>
            <h2 className="mb-2 font-semibold">Your earnings</h2>
            <dl className="flex flex-col gap-1 text-sm">
              <div className="flex justify-between">
                <dt>Items</dt>
                <dd className="tabular-nums">{formatNaira(o.subtotal)}</dd>
              </div>
              <div className="text-muted flex justify-between">
                <dt>Cartopia fee</dt>
                <dd className="tabular-nums">−{formatNaira(o.commission_total)}</dd>
              </div>
              <div className="border-border flex justify-between border-t pt-1 font-semibold">
                <dt>You receive</dt>
                <dd className="tabular-nums">{formatNaira(o.you_receive)}</dd>
              </div>
            </dl>
            {o.payouts.map((p) => (
              <p key={p.kind} className="mt-2 flex justify-between gap-2 text-sm">
                <span>
                  {PAYOUT_KIND[p.kind]}: {PAYOUT_TEXT[p.status]}
                </span>
                <span className="tabular-nums">{formatNaira(p.amount)}</span>
              </p>
            ))}
            <p className="text-muted mt-2 text-xs">
              {o.status === "cancelled"
                ? "Refunded to the buyer."
                : o.status === "completed"
                  ? ""
                  : o.is_preorder
                    ? "Part is released when you mark the item bought; the rest after delivery and the return window."
                    : "Held by Cartopia until the return window closes after delivery."}
            </p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardContent>
          <h2 className="font-semibold">Items</h2>
          <OrderItemList items={o.items} />
        </CardContent>
      </Card>

      <Dialog
        open={dialog === "ship"}
        onClose={close}
        title="Mark as shipped"
        description="Send the parcel with your courier, then record it here so the buyer knows."
      >
        {failure && <Alert tone="danger">{failure}</Alert>}
        <Field label="Courier or rider" optional>
          <Input maxLength={80} value={carrier} onChange={(e) => setCarrier(e.target.value)} />
        </Field>
        <Field label="Tracking number" optional>
          <Input maxLength={80} value={tracking} onChange={(e) => setTracking(e.target.value)} />
        </Field>
        <Button
          loading={action.isPending}
          onClick={() =>
            action.mutate(
              { type: "ship", carrier: carrier.trim(), tracking: tracking.trim() },
              { onSuccess: close },
            )
          }
        >
          Confirm shipped
        </Button>
      </Dialog>
      {dialog === "cancel" && (
        <ReasonDialog
          title="Cancel this order?"
          description={`The buyer gets everything they've paid back. Anything already released to you is taken from your next payout. This can't be undone.`}
          label="Reason (the buyer sees it)"
          confirm="Cancel and refund"
          danger
          loading={action.isPending}
          error={failure}
          onClose={close}
          onConfirm={(reason) => action.mutate({ type: "cancel", reason }, { onSuccess: close })}
        />
      )}
    </div>
  );
}
