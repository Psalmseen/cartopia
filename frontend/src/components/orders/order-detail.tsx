"use client";

import { ArrowLeft, MessageCircle, Truck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useState } from "react";

import { DisputeStatusBadge } from "@/components/disputes/dispute-list";
import { AddressBlock } from "@/components/orders/address-block";
import { OrderItemList } from "@/components/orders/item-list";
import { ReasonDialog } from "@/components/orders/reason-dialog";
import { OrderStatusBadge, Timeline } from "@/components/orders/status";
import { ReturnStatusBadge } from "@/components/returns/return-list";
import { ReviewForm } from "@/components/reviews/review-form";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import {
  payAgain,
  payBalance,
  useBuyerAction,
  useOrder,
  type Order,
  type SellerOrder,
} from "@/lib/orders";
import { useMyReviews, type ReviewedItem } from "@/lib/reviews";
import { dayLabel, dayOf } from "@/lib/time";

function confirmText(dialog: "confirm" | "cancel" | "give_up" | "cancel_late", s: SellerOrder) {
  if (dialog === "confirm") {
    return {
      title: "Confirm you received it?",
      description:
        "Only confirm once the items are in your hands. This starts the countdown to paying the seller.",
    };
  }
  if (dialog === "give_up") {
    const fee = s.plan!.fee_amount;
    return {
      title: "Cancel without paying the balance?",
      description: fee
        ? `You'll get your payment back less the ${formatNaira(fee)} cancellation fee you agreed to.`
        : "Your payment goes back to your original payment method.",
    };
  }
  return {
    title: "Cancel this order?",
    description: `${dialog === "cancel_late" || s.plan ? "Everything you've paid" : formatNaira(s.subtotal)} will be refunded to your original payment method.`,
  };
}

/** What has been paid on an instalment order, and the button for the rest. */
function BalancePanel({ order, parcel: s }: { order: Order; parcel: SellerOrder }) {
  const [error, setError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const plan = s.plan;
  if (!plan || !["partially_paid", "paid"].includes(plan.status)) return null;
  if (plan.status === "paid") {
    return <p className="text-success text-sm font-medium">Both instalments paid.</p>;
  }
  return (
    <Alert tone="warning" title={`Balance of ${formatNaira(plan.balance_amount)} to pay`}>
      <p>
        You&apos;ve paid {formatNaira(plan.first_amount)} of {formatNaira(plan.total)}. Pay the rest
        by <strong>{dayOf(plan.due_at)}</strong>; the seller ships once it&apos;s paid.
        {plan.fee_amount > 0 &&
          ` If it isn't paid, the order is cancelled and ${formatNaira(plan.fee_amount)} is kept.`}
      </p>
      {error && <p className="text-danger">{error}</p>}
      {s.actions.includes("pay_balance") && (
        <Button
          size="sm"
          className="mt-2"
          loading={paying}
          onClick={async () => {
            setPaying(true);
            try {
              window.location.assign((await payBalance(order.id)).payment_url);
            } catch (e) {
              setError(messageOf(e));
              setPaying(false);
            }
          }}
        >
          Pay balance
        </Button>
      )}
    </Alert>
  );
}

/** The parcel's items, each with a way to review it once it has arrived. */
function Reviewable({ parcel: s }: { parcel: SellerOrder }) {
  const received = ["delivered", "completed"].includes(s.status) && !s.not_received_at;
  const { data } = useMyReviews(received);
  const [open, setOpen] = useState<ReviewedItem | null>(null);
  return (
    <>
      <OrderItemList
        items={s.items}
        action={(item) => {
          const waiting = data?.waiting.find((w) => w.order_item_id === item.id);
          if (received && waiting) {
            return (
              <button
                type="button"
                className="text-primary mt-1 text-sm font-semibold hover:underline"
                onClick={() => setOpen(waiting)}
              >
                Write a review
              </button>
            );
          }
          return data?.written.some((r) => r.item.order_item_id === item.id) ? (
            <Link href="/account/reviews" className="text-muted mt-1 block text-sm hover:underline">
              You reviewed this
            </Link>
          ) : null;
        }}
      />
      {open && (
        <Dialog open onClose={() => setOpen(null)} title="Review">
          <ReviewForm item={open} onDone={() => setOpen(null)} />
        </Dialog>
      )}
    </>
  );
}

function Parcel({ order, parcel: s }: { order: Order; parcel: SellerOrder }) {
  const action = useBuyerAction(order.id);
  const router = useRouter();
  const [dialog, setDialog] = useState<
    "confirm" | "cancel" | "not_received" | "give_up" | "cancel_late" | null
  >(null);
  const close = () => {
    setDialog(null);
    action.reset();
  };
  const run = (a: Parameters<typeof action.mutate>[0]) =>
    action.mutate(a, { onSuccess: () => setDialog(null) });
  const error = action.error ? messageOf(action.error) : null;
  const can = (name: string) => s.actions.includes(name);

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="font-semibold">{s.store.name}</h2>
            <p className="text-muted text-xs">{s.number}</p>
          </div>
          <OrderStatusBadge status={s.status} />
        </div>
        <Timeline order={s} paidAt={order.paid_at} />

        {s.not_received_at && (
          <Alert tone="warning" title="You reported this as not received">
            The seller&apos;s payment is held while it&apos;s sorted out.
          </Alert>
        )}
        {s.disputes.map((d) => (
          <Link
            key={d.id}
            href={`/account/disputes/${d.id}`}
            className="border-border hover:bg-surface-muted flex items-center justify-between gap-2 rounded-md border p-3 text-sm"
          >
            <span className="font-medium">Problem report {d.reference}</span>
            <DisputeStatusBadge status={d.status} />
          </Link>
        ))}
        {s.status === "cancelled" && order.status !== "pending_payment" && (
          <Alert tone="info" title={s.cancel_reason ?? "Cancelled"}>
            {s.refund_status &&
              (s.refund_status === "processed"
                ? `${formatNaira(s.refunded_amount)} was refunded to your original payment method.`
                : `Your refund of ${formatNaira(s.refunded_amount)} is on its way to your original payment method.`)}
            {s.plan?.status === "defaulted" &&
              s.plan.fee_amount > 0 &&
              ` The ${formatNaira(s.plan.fee_amount)} cancellation fee was kept.`}
          </Alert>
        )}
        <BalancePanel order={order} parcel={s} />
        {s.status === "sourcing" && s.source_by && (
          <p className="text-muted text-sm">
            {can("cancel_late")
              ? "The seller hasn't got your item in time. You can cancel for a full refund."
              : `The seller is getting your item. If they haven't by ${dayOf(s.source_by)}, you can cancel for a full refund.`}
          </p>
        )}
        {(s.carrier || s.tracking_number) && (
          <p className="flex items-center gap-2 text-sm">
            <Truck className="text-primary size-4" aria-hidden />
            {[s.carrier, s.tracking_number].filter(Boolean).join(" · ")}
          </p>
        )}
        {s.status === "delivered" && s.delivery_confirmed_by === "auto" && !s.not_received_at && (
          <p className="text-muted text-sm">
            Marked delivered automatically. Please confirm, or tell us if it didn&apos;t arrive.
          </p>
        )}

        <Reviewable parcel={s} />
        {s.returns.map((r) => (
          <Link
            key={r.id}
            href={`/account/returns/${r.id}`}
            className="border-border hover:bg-surface-muted flex items-center justify-between gap-2 rounded-md border p-3 text-sm"
          >
            <span className="font-medium">Return {r.reference}</span>
            <ReturnStatusBadge status={r.status} />
          </Link>
        ))}
        {can("request_return") && s.return_by && (
          <p className="text-muted text-xs">Returns can be requested until {dayOf(s.return_by)}.</p>
        )}

        <div className="flex flex-wrap gap-2">
          {can("confirm_received") && (
            <Button onClick={() => setDialog("confirm")}>I&apos;ve received it</Button>
          )}
          {can("report_not_received") && (
            <Button variant="secondary" onClick={() => setDialog("not_received")}>
              Not received
            </Button>
          )}
          {can("open_dispute") && (
            <Link
              href={`/account/disputes/new?parcel=${s.id}`}
              className={buttonVariants({ variant: "secondary" })}
            >
              Report a problem
            </Link>
          )}
          {can("request_return") && (
            <Link
              href={`/account/returns/new?parcel=${s.id}`}
              className={buttonVariants({ variant: "secondary" })}
            >
              Return items
            </Link>
          )}
          {can("cancel") && (
            <Button variant="ghost" className="text-danger" onClick={() => setDialog("cancel")}>
              Cancel and refund
            </Button>
          )}
          {can("cancel_late") && (
            <Button variant="secondary" onClick={() => setDialog("cancel_late")}>
              Cancel for a full refund
            </Button>
          )}
          {can("give_up") && (
            <Button variant="ghost" className="text-danger" onClick={() => setDialog("give_up")}>
              Cancel order
            </Button>
          )}
          <Link
            href={`/inbox/new?seller=${s.store.slug}`}
            className={buttonVariants({ variant: "ghost" })}
          >
            <MessageCircle aria-hidden /> Message seller
          </Link>
        </div>
      </CardContent>

      {dialog && dialog !== "not_received" && (
        <Dialog open onClose={close} {...confirmText(dialog, s)}>
          {error && <Alert tone="danger">{error}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close}>
              Back
            </Button>
            <Button
              variant={dialog === "confirm" ? "primary" : "danger"}
              loading={action.isPending}
              onClick={() => run({ type: dialog, sellerOrderId: s.id })}
            >
              {dialog === "confirm" ? "Yes, I have it" : "Cancel order"}
            </Button>
          </div>
        </Dialog>
      )}
      {dialog === "not_received" && (
        <ReasonDialog
          title="Report a delivery problem"
          description="We'll hold the seller's payout and look into it."
          label="What happened?"
          confirm="Send report"
          loading={action.isPending}
          error={error}
          onClose={close}
          onConfirm={(reason) =>
            action.mutate(
              { type: "not_received", sellerOrderId: s.id, reason },
              {
                // Straight to the report, where the seller will answer.
                onSuccess: (updated) => {
                  const report = updated.seller_orders.find((x) => x.id === s.id)?.disputes.at(-1);
                  if (report) router.push(`/account/disputes/${report.id}`);
                },
              },
            )
          }
        />
      )}
    </Card>
  );
}

export function OrderDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { data: order, error } = useOrder(id);
  const action = useBuyerAction(id);
  const [payError, setPayError] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!order) return <PageSpinner />;
  const unpaid = order.status === "pending_payment";

  return (
    <div className="flex flex-col gap-4">
      <Link href="/account/orders" className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> My orders
      </Link>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Order {order.reference}</h1>
        <p className="text-muted text-sm">
          {dayLabel(order.created_at)} · {formatNaira(order.total)}
        </p>
      </div>
      {unpaid && (
        <Alert tone="warning" title="This order isn't paid yet">
          {(payError || action.error) && (
            <p className="text-danger">{payError ?? messageOf(action.error)}</p>
          )}
          <div className="mt-1 flex flex-wrap gap-2">
            <Button
              size="sm"
              loading={paying}
              onClick={async () => {
                setPaying(true);
                try {
                  window.location.assign((await payAgain(order.id)).payment_url);
                } catch (e) {
                  setPayError(messageOf(e));
                  setPaying(false);
                }
              }}
            >
              Pay now
            </Button>
            <Button
              size="sm"
              variant="ghost"
              loading={action.isPending}
              onClick={() => action.mutate({ type: "cancel_unpaid" })}
            >
              Cancel order
            </Button>
          </div>
        </Alert>
      )}
      {order.seller_orders.map((s) => (
        <Parcel key={s.id} order={order} parcel={s} />
      ))}
      <Card>
        <CardContent>
          <h2 className="mb-2 font-semibold">Delivering to</h2>
          <AddressBlock address={order.shipping_address} />
        </CardContent>
      </Card>
    </div>
  );
}
