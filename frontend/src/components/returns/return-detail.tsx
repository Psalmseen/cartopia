"use client";

import { ArrowLeft, MapPin, MessageCircle } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";

import { ReasonDialog } from "@/components/orders/reason-dialog";
import { ReturnStatusBadge } from "@/components/returns/return-list";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import {
  RETURN_REASONS,
  RETURN_STATUS,
  useReturn,
  useReturnAction,
  type Return,
  type ReturnAction,
} from "@/lib/returns";
import { deadline, shortWhen } from "@/lib/time";

type Side = "buyer" | "seller" | "admin";
type Open = "sent" | "approve" | "reject" | "appeal" | "pass" | "fail" | null;

/** What happens next, in the viewer's words. */
function nextStep(r: Return, side: Side): string | null {
  const delivery = (own: boolean) => (own ? "You pay the delivery." : "");
  const by = r.deadline_at ? deadline(r.deadline_at) : "";
  const buyer = side === "buyer";
  switch (r.status) {
    case "requested":
      return buyer
        ? `The seller has until ${by} to answer, or it's approved automatically.`
        : `Answer by ${by}, or the return is approved automatically. Your payout is on hold.`;
    case "approved":
      return buyer
        ? `Send the items by ${by} and mark them sent, or the return is cancelled. ${r.fault ? "The seller pays the delivery: agree it with them first." : delivery(true)}`
        : `Waiting for the buyer to send the items (until ${by}).`;
    case "in_transit":
      return buyer
        ? `The seller confirms when it arrives. If they haven't by ${by}, Cartopia steps in.`
        : `Mark it received when it arrives. After ${by} Cartopia steps in.`;
    case "received":
      return buyer
        ? "The seller is checking the items."
        : `Check the items and decide by ${by}. After that Cartopia steps in.`;
    case "inspection_failed":
      return buyer
        ? `If you disagree, ask Cartopia to review by ${by}.`
        : `The buyer has until ${by} to ask Cartopia to review.`;
    case "escalated":
      return "Cartopia is looking into it and will decide.";
    default:
      return null;
  }
}

export function ReturnDetail({ params, side }: { params: Promise<{ id: string }>; side: Side }) {
  const { id } = use(params);
  const { data: r, error } = useReturn(id);
  const action = useReturnAction(id);
  const [open, setOpen] = useState<Open>(null);
  const [carrier, setCarrier] = useState("");
  const [tracking, setTracking] = useState("");
  const [instructions, setInstructions] = useState("");

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!r) return <PageSpinner />;
  const can = (name: string) => r.actions.includes(name);
  const failure = action.error ? messageOf(action.error) : null;
  const close = () => {
    setOpen(null);
    action.reset();
  };
  const run = (a: ReturnAction) => action.mutate(a, { onSuccess: () => setOpen(null) });
  const step = nextStep(r, side);
  // An admin reads here and decides from the attention queue.
  const back = {
    buyer: "/account/returns",
    seller: "/seller/returns",
    admin: "/admin/orders",
  }[side];
  const order = {
    buyer: `/account/orders/${r.order_id}`,
    seller: `/seller/orders/${r.seller_order_id}`,
    admin: null,
  }[side];

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <Link href={back} className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden />
        {side === "admin" ? "Needs attention" : "Returns"}
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">Return {r.reference}</h1>
        <ReturnStatusBadge status={r.status} />
      </div>
      <p className="text-muted text-sm">
        {side === "buyer" ? r.store_name : r.buyer_name}
        {side === "admin" && ` · ${r.store_name}`} · order{" "}
        {order ? (
          <Link href={order} className="text-primary">
            {r.order_number}
          </Link>
        ) : (
          r.order_number
        )}
      </p>
      {step && <Alert tone="info">{step}</Alert>}
      {r.dispute_id && (
        <Link
          href={`/${side === "buyer" ? "account" : side}/disputes/${r.dispute_id}`}
          className="text-primary text-sm font-medium"
        >
          See the problem report behind this return
        </Link>
      )}
      {r.status === "refunded" && (
        <Alert tone="success" title={`${formatNaira(r.refund_amount)} refunded`}>
          {r.refund_status === "processed"
            ? "Sent to the original payment method."
            : "On its way to the original payment method."}
        </Alert>
      )}
      {r.seller_note && (
        <Alert tone="warning" title="From the seller">
          {r.seller_note}
        </Alert>
      )}
      {r.admin_note && (
        <Alert tone="info" title="Cartopia's decision">
          {r.admin_note}
        </Alert>
      )}
      {failure && !open && <Alert tone="danger">{failure}</Alert>}

      {r.actions.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {can("approve") && <Button onClick={() => setOpen("approve")}>Approve return</Button>}
          {can("reject") && (
            <Button variant="secondary" onClick={() => setOpen("reject")}>
              Decline
            </Button>
          )}
          {can("sent") && <Button onClick={() => setOpen("sent")}>I&apos;ve sent it</Button>}
          {can("receive") && (
            <Button loading={action.isPending} onClick={() => run({ type: "receive" })}>
              Mark as received
            </Button>
          )}
          {can("inspect") && (
            <>
              <Button onClick={() => setOpen("pass")}>Items are fine: refund</Button>
              <Button variant="secondary" onClick={() => setOpen("fail")}>
                There&apos;s a problem
              </Button>
            </>
          )}
          {can("appeal") && (
            <Button onClick={() => setOpen("appeal")}>Ask Cartopia to review</Button>
          )}
          {can("cancel") && (
            <Button
              variant="ghost"
              loading={action.isPending}
              onClick={() => run({ type: "cancel" })}
            >
              Cancel return
            </Button>
          )}
        </div>
      )}

      {r.ship_to && ["approved", "in_transit", "received"].includes(r.status) && (
        <Card>
          <CardContent className="text-sm">
            <h2 className="mb-2 flex items-center gap-2 text-base font-semibold">
              <MapPin className="text-primary size-4" aria-hidden />
              {side === "buyer" ? "Send it to" : "Coming to"}
            </h2>
            <p className="font-medium">{r.ship_to.name}</p>
            <p>
              {r.ship_to.address}, {r.ship_to.city}, {r.ship_to.state}
            </p>
            <a href={`tel:${r.ship_to.phone}`} className="text-primary">
              {r.ship_to.phone}
            </a>
            {r.ship_to.instructions && <p className="mt-2">{r.ship_to.instructions}</p>}
            {(r.carrier || r.tracking_number) && (
              <p className="text-muted mt-2">
                Sent with {[r.carrier, r.tracking_number].filter(Boolean).join(" · ")}
              </p>
            )}
          </CardContent>
        </Card>
      )}

      <Card>
        <CardContent>
          <h2 className="font-semibold">Items · {formatNaira(r.refund_amount)}</h2>
          <ul className="divide-border divide-y">
            {r.items.map((item) => (
              <li
                key={`${item.product_slug}-${item.variant_label}`}
                className="flex gap-3 py-3 text-sm"
              >
                {item.thumb_url ? (
                  // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
                  <img src={item.thumb_url} alt="" className="size-14 rounded-md object-cover" />
                ) : (
                  <span className="bg-surface-muted size-14 rounded-md" />
                )}
                <span className="min-w-0 flex-1">
                  <span className="line-clamp-2 font-medium">{item.title}</span>
                  <span className="text-muted block text-xs">
                    {item.variant_label !== "Default" && `${item.variant_label} · `}
                    {item.quantity} × {formatNaira(item.unit_price)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          <p className="text-sm">
            <strong>Reason:</strong> {RETURN_REASONS[r.reason]}
          </p>
          {r.comment && <p className="mt-1 text-sm break-words">{r.comment}</p>}
          {r.appeal_note && (
            <p className="mt-1 text-sm break-words">
              <strong>Buyer&apos;s reply:</strong> {r.appeal_note}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardContent>
          <h2 className="mb-2 font-semibold">History</h2>
          <ol aria-label="Return history" className="border-border flex flex-col border-l pl-4">
            {r.timeline.map((e, i) => (
              <li key={i} className="relative pb-3 text-sm last:pb-0">
                <span className="bg-primary absolute top-1.5 -left-[1.3rem] size-2 rounded-full" />
                <span className="font-medium">{RETURN_STATUS[e.status][0]}</span>{" "}
                <span className="text-muted">· {shortWhen(e.at)}</span>
                {e.note && <span className="text-muted block break-words">{e.note}</span>}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>
      {side === "buyer" && (
        <Link
          href={`/account/orders/${r.order_id}`}
          className={buttonVariants({ variant: "ghost", className: "self-start" })}
        >
          <MessageCircle aria-hidden /> View the order to message the seller
        </Link>
      )}

      {open === "approve" && (
        <Dialog
          open
          onClose={close}
          title="Approve this return?"
          description="The buyer sees your store address and phone number, and pays the delivery."
        >
          {failure && <Alert tone="danger">{failure}</Alert>}
          <Field label="Instructions for the buyer" optional>
            <Textarea
              maxLength={500}
              value={instructions}
              onChange={(e) => setInstructions(e.target.value)}
            />
          </Field>
          <Button
            loading={action.isPending}
            onClick={() =>
              run({ type: "approve", body: { instructions: instructions.trim() || null } })
            }
          >
            Approve
          </Button>
        </Dialog>
      )}
      {open === "sent" && (
        <Dialog
          open
          onClose={close}
          title="Mark as sent"
          description="Keep your receipt from the courier until you're refunded."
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
              run({
                type: "sent",
                body: {
                  carrier: carrier.trim() || null,
                  tracking_number: tracking.trim() || null,
                },
              })
            }
          >
            Confirm sent
          </Button>
        </Dialog>
      )}
      {open === "pass" && (
        <Dialog
          open
          onClose={close}
          title={`Refund ${formatNaira(r.refund_amount)}?`}
          description="The buyer is refunded now and it comes out of this order's money. This can't be undone."
        >
          {failure && <Alert tone="danger">{failure}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close}>
              Back
            </Button>
            <Button
              loading={action.isPending}
              onClick={() => run({ type: "inspect", body: { passed: true } })}
            >
              Refund buyer
            </Button>
          </div>
        </Dialog>
      )}
      {(open === "reject" || open === "fail" || open === "appeal") && (
        <ReasonDialog
          title={
            open === "reject"
              ? "Decline this return?"
              : open === "fail"
                ? "What's wrong with the items?"
                : "Ask Cartopia to review"
          }
          description={
            open === "appeal" ? "Say why you disagree with the seller." : "The buyer sees this."
          }
          label="Reason"
          confirm={
            open === "reject" ? "Decline return" : open === "fail" ? "Send" : "Send to Cartopia"
          }
          danger={open === "reject"}
          loading={action.isPending}
          error={failure}
          onClose={close}
          onConfirm={(note) =>
            run(
              open === "fail"
                ? { type: "inspect", body: { passed: false, note } }
                : { type: open, note },
            )
          }
        />
      )}
    </div>
  );
}
