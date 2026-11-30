"use client";

import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";

import { MessageBubble } from "@/components/chat/message-bubble";
import {
  ProposeDialog,
  ReplacementDialog,
  RulingDialog,
} from "@/components/disputes/dispute-dialogs";
import { DisputeStatusBadge } from "@/components/disputes/dispute-list";
import { DisputeThread, EvidenceGallery } from "@/components/disputes/dispute-thread";
import { ReasonDialog } from "@/components/orders/reason-dialog";
import { ReturnStatusBadge } from "@/components/returns/return-list";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import {
  DISPUTE_REASONS,
  DISPUTE_STATUS,
  REMEDY,
  useDispute,
  useDisputeAction,
  useRelatedChat,
  type Dispute,
  type DisputeAction,
} from "@/lib/disputes";
import { formatNaira } from "@/lib/money";
import { deadline, shortWhen } from "@/lib/time";

type Side = "buyer" | "seller" | "admin";
type Open =
  "accept" | "reject" | "escalate" | "withdraw" | "propose" | "send_replacement" | "resolve" | null;

function nextStep(d: Dispute, side: Side): string | null {
  const by = d.deadline_at ? deadline(d.deadline_at) : "";
  const buyer = side === "buyer";
  switch (d.status) {
    case "awaiting_seller":
      return side === "seller"
        ? `Answer by ${by}, or Cartopia decides. Your payment for this order is held.`
        : `The seller has until ${by} to answer.`;
    case "awaiting_buyer":
      if (!buyer) return `Waiting for the buyer until ${by}.`;
      return d.proposal
        ? `Accept the seller's offer or ask Cartopia to decide by ${by}.`
        : `If you disagree, ask Cartopia to decide by ${by}. Otherwise this closes.`;
    case "replacing":
      if (!d.replacement_sent_at) {
        return side === "seller"
          ? `Send the replacement by ${by} and mark it sent.`
          : `The seller has until ${by} to send your replacement.`;
      }
      return buyer
        ? `Confirm when it arrives. After ${by} it's treated as received.`
        : `Waiting for the buyer to confirm (until ${by}).`;
    case "escalated":
      return "Cartopia is looking at the evidence and will decide.";
    default:
      return null;
  }
}

function offer(d: Dispute) {
  return d.proposal === "partial_refund"
    ? `${formatNaira(d.proposal_amount)} back, keeping the items`
    : "a replacement";
}

/** The yes/no confirmations. */
function confirmation(open: "accept" | "withdraw", d: Dispute, side: Side) {
  if (open === "withdraw") {
    return {
      title: "Withdraw this report?",
      description:
        d.reason === "not_delivered"
          ? "Only withdraw if the order has arrived."
          : "The seller's payment is released as usual.",
      confirm: "Withdraw",
    };
  }
  if (side === "seller") {
    return d.reason === "not_delivered"
      ? {
          title: "Refund the whole order?",
          description: "You agree it didn't arrive. The buyer is refunded now.",
          confirm: "Refund buyer",
        }
      : {
          title: "Accept this report?",
          description: `The buyer sends the items back at your cost and is refunded ${formatNaira(d.claim_amount)} once you receive them.`,
          confirm: "Accept report",
        };
  }
  return d.proposal
    ? { title: "Accept the offer?", description: `You get ${offer(d)}.`, confirm: "Accept offer" }
    : {
        title: "Accept the seller's answer?",
        description: "The report closes without a refund.",
        confirm: "Close report",
      };
}

function RelatedChat({ id }: { id: string }) {
  const { data, error } = useRelatedChat(id, true);
  return (
    <Card>
      <CardContent>
        <h2 className="mb-2 font-semibold">Their chat (read only)</h2>
        {error && <Alert tone="danger">{messageOf(error)}</Alert>}
        {data && !data.length && <p className="text-muted text-sm">They haven&apos;t chatted.</p>}
        <ol aria-label="Related chat" className="flex max-h-96 flex-col gap-2 overflow-y-auto">
          {data?.map((m) => (
            <MessageBubble key={m.id} message={m} own={m.from_seller} />
          ))}
        </ol>
        {!!data?.length && (
          <p className="text-muted mt-2 text-xs">The seller&apos;s messages are on the right.</p>
        )}
      </CardContent>
    </Card>
  );
}

export function DisputeDetail({ params, side }: { params: Promise<{ id: string }>; side: Side }) {
  const { id } = use(params);
  const { data: d, error } = useDispute(id);
  const action = useDisputeAction(id);
  const [open, setOpen] = useState<Open>(null);

  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!d) return <PageSpinner />;
  const can = (name: string) => d.actions.includes(name);
  const failure = action.error ? messageOf(action.error) : null;
  const close = () => {
    setOpen(null);
    action.reset();
  };
  const run = (a: DisputeAction) => action.mutate(a, { onSuccess: () => setOpen(null) });
  const dialog = { dispute: d, loading: action.isPending, error: failure, onClose: close, run };
  const step = nextStep(d, side);
  const back = `/${side === "buyer" ? "account" : side}/disputes`;
  const order = {
    buyer: `/account/orders/${d.order_id}`,
    seller: `/seller/orders/${d.seller_order_id}`,
    admin: null,
  }[side];

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-4">
      <Link href={back} className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> Problem reports
      </Link>
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-bold tracking-tight">Report {d.reference}</h1>
        <DisputeStatusBadge status={d.status} />
      </div>
      <p className="text-muted text-sm">
        {side !== "seller" && d.store_name}
        {side === "admin" && " · "}
        {side !== "buyer" && d.buyer_name} · order{" "}
        {order ? (
          <Link href={order} className="text-primary">
            {d.order_number}
          </Link>
        ) : (
          d.order_number
        )}
      </p>
      {step && <Alert tone="info">{step}</Alert>}
      {d.status === "resolved_buyer" && (
        <Alert tone="success" title={d.resolution ? REMEDY[d.resolution] : "Resolved"}>
          {d.resolved_amount != null &&
            `${formatNaira(d.resolved_amount)} goes back to the original payment method.`}
        </Alert>
      )}
      {d.linked_return && (
        <Link
          href={
            side === "admin"
              ? `/admin/returns/${d.linked_return.id}`
              : `/${side === "buyer" ? "account" : "seller"}/returns/${d.linked_return.id}`
          }
          className="border-border bg-surface hover:bg-surface-muted flex items-center justify-between gap-2 rounded-md border p-3 text-sm"
        >
          <span className="font-medium">
            Return {d.linked_return.reference} (the seller pays delivery)
          </span>
          <ReturnStatusBadge status={d.linked_return.status} />
        </Link>
      )}
      {d.status === "awaiting_buyer" && (
        <Alert
          tone="warning"
          title={d.proposal ? `The seller offers ${offer(d)}` : "The seller disagrees"}
        >
          {d.seller_note}
        </Alert>
      )}
      {d.admin_note && (
        <Alert tone="info" title="Cartopia's decision">
          {d.admin_note}
        </Alert>
      )}
      {d.replacement_sent_at && (d.replacement_carrier || d.replacement_tracking) && (
        <p className="text-muted text-sm">
          Replacement sent with{" "}
          {[d.replacement_carrier, d.replacement_tracking].filter(Boolean).join(" · ")}
        </p>
      )}
      {failure && !open && <Alert tone="danger">{failure}</Alert>}

      {d.actions.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {can("accept") && (
            <Button onClick={() => setOpen("accept")}>
              {side === "seller" ? "Accept report" : d.proposal ? "Accept offer" : "Accept answer"}
            </Button>
          )}
          {can("propose") && (
            <Button variant="secondary" onClick={() => setOpen("propose")}>
              Make an offer
            </Button>
          )}
          {can("reject") && (
            <Button variant="ghost" onClick={() => setOpen("reject")}>
              Disagree
            </Button>
          )}
          {can("send_replacement") && (
            <Button onClick={() => setOpen("send_replacement")}>Replacement sent</Button>
          )}
          {can("confirm_replacement") && (
            <Button loading={action.isPending} onClick={() => run({ type: "confirm_replacement" })}>
              I&apos;ve received the replacement
            </Button>
          )}
          {can("escalate") && (
            <Button variant="secondary" onClick={() => setOpen("escalate")}>
              Ask Cartopia to decide
            </Button>
          )}
          {can("withdraw") && (
            <Button variant="ghost" onClick={() => setOpen("withdraw")}>
              Withdraw
            </Button>
          )}
          {can("resolve") && <Button onClick={() => setOpen("resolve")}>Make a decision</Button>}
        </div>
      )}

      <Card>
        <CardContent>
          <h2 className="font-semibold">
            {DISPUTE_REASONS[d.reason]} · {formatNaira(d.claim_amount)}
          </h2>
          <p className="mt-1 text-sm break-words whitespace-pre-wrap">{d.description}</p>
          <ul className="divide-border mt-2 divide-y">
            {d.items.map((item) => (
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
        </CardContent>
      </Card>

      <EvidenceGallery dispute={d} />
      <DisputeThread dispute={d} />
      {side === "admin" && <RelatedChat id={d.id} />}

      <Card>
        <CardContent>
          <h2 className="mb-2 font-semibold">History</h2>
          <ol aria-label="Report history" className="border-border flex flex-col border-l pl-4">
            {d.timeline.map((e, i) => (
              <li key={i} className="relative pb-3 text-sm last:pb-0">
                <span className="bg-primary absolute top-1.5 -left-[1.3rem] size-2 rounded-full" />
                <span className="font-medium">{DISPUTE_STATUS[e.status][0]}</span>{" "}
                <span className="text-muted">· {shortWhen(e.at)}</span>
                {e.note && !(i === 0) && (
                  <span className="text-muted block break-words">{e.note}</span>
                )}
              </li>
            ))}
          </ol>
        </CardContent>
      </Card>

      {(open === "accept" || open === "withdraw") && (
        <Dialog
          open
          onClose={close}
          title={confirmation(open, d, side).title}
          description={confirmation(open, d, side).description}
        >
          {failure && <Alert tone="danger">{failure}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close}>
              Back
            </Button>
            <Button loading={action.isPending} onClick={() => run({ type: open })}>
              {confirmation(open, d, side).confirm}
            </Button>
          </div>
        </Dialog>
      )}
      {(open === "reject" || open === "escalate") && (
        <ReasonDialog
          title={open === "reject" ? "Disagree with this report?" : "Ask Cartopia to decide"}
          description={
            open === "reject"
              ? "The buyer can accept your answer or ask Cartopia to decide."
              : "Say why you don't agree with the seller."
          }
          label="Your reason"
          confirm={open === "reject" ? "Send answer" : "Send to Cartopia"}
          loading={action.isPending}
          error={failure}
          onClose={close}
          onConfirm={(note) => run({ type: open, note })}
        />
      )}
      {open === "propose" && <ProposeDialog {...dialog} />}
      {open === "send_replacement" && <ReplacementDialog {...dialog} />}
      {open === "resolve" && <RulingDialog {...dialog} />}
    </div>
  );
}
