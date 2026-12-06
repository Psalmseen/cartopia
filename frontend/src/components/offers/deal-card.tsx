"use client";

import { CircleHelp, HandCoins, ReceiptText } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import {
  ConfirmRequestDialog,
  CounterDialog,
  DeclineRequestDialog,
  QuoteOfferDialog,
  ReplyOfferDialog,
  ReplyRequestDialog,
} from "@/components/offers/deal-dialogs";
import { Badge } from "@/components/ui/badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import type { Side } from "@/lib/chat";
import { cardStatus, useDealAction, type DealCard } from "@/lib/deals";
import { formatNaira } from "@/lib/money";
import { deadline } from "@/lib/time";

export type DealKind = "request" | "offer" | "quote";

const MAX_ROUNDS = 5;
const TITLES = { request: "Availability request", offer: "Offer", quote: "Quote" };
const ICONS = { request: CircleHelp, offer: HandCoins, quote: ReceiptText };

type Tone = "neutral" | "info" | "warning" | "success" | "danger";
const STATUS: Record<string, [string, Tone]> = {
  pending: ["Waiting for seller", "warning"],
  confirmed: ["Confirmed", "success"],
  open: ["Waiting for reply", "warning"],
  accepted: ["Accepted", "success"],
  countered: ["Countered", "neutral"],
  declined: ["Declined", "danger"],
  auto_declined: ["Declined", "danger"],
  withdrawn: ["Withdrawn", "neutral"],
  cancelled: ["Cancelled", "neutral"],
  expired: ["Expired", "neutral"],
  active: ["Ready to pay", "info"],
  checkout: ["Payment started", "warning"],
  used: ["Paid", "success"],
};

type Open =
  | "reply_request"
  | "confirm"
  | "decline_request"
  | "counter"
  | "reply_offer"
  | "quote_offer"
  | null;

/** A request, offer or quote in a chat, with whatever this side can do about it. */
export function DealCardView({
  kind,
  card,
  side,
}: {
  kind: DealKind;
  card: DealCard;
  /** Omitted when someone else is reading (an admin reviewing a report): no actions. */
  side?: Side;
}) {
  const action = useDealAction(card.id);
  const [open, setOpen] = useState<Open>(null);
  const status = cardStatus(card);
  const [label, tone] = STATUS[status] ?? [status, "neutral" as const];
  const Icon = ICONS[kind];
  const selling = side === "selling";
  const buying = side === "buying";
  const myOffer = card.from_seller === selling;
  const title =
    kind === "offer" && (card.round ?? 1) > 1
      ? "Counter-offer"
      : kind === "request" && !card.preorder
        ? "Instalment request"
        : TITLES[kind];
  const close = () => setOpen(null);

  return (
    <article
      aria-label={`${title}: ${card.title}`}
      className="border-border bg-surface flex w-80 max-w-full flex-col gap-2 rounded-lg border p-3 text-sm"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-1.5 font-semibold whitespace-nowrap">
          <Icon className="text-primary size-4" aria-hidden /> {title}
        </p>
        <Badge tone={tone} className="whitespace-nowrap">
          {label}
        </Badge>
      </div>
      <Link href={`/products/${card.product.slug}`} className="flex items-center gap-2">
        {card.product.thumb_url && (
          // eslint-disable-next-line @next/next/no-img-element -- product thumbnail
          <img src={card.product.thumb_url} alt="" className="size-12 rounded-md object-cover" />
        )}
        <span className="min-w-0">
          <span className="line-clamp-1 font-medium">{card.title}</span>
          <span className="text-muted text-xs">
            {card.variant_label !== "Default" && `${card.variant_label} · `}Qty {card.quantity}
          </span>
        </span>
      </Link>
      {card.unit_price != null ? (
        <p className="tabular-nums">
          <strong className="text-lg">{formatNaira(card.unit_price)}</strong>
          {card.quantity > 1 && <span className="text-muted"> each</span>}
          {card.list_price != null && card.list_price !== card.unit_price && (
            <span className="text-muted ml-2 line-through">{formatNaira(card.list_price)}</span>
          )}
        </p>
      ) : card.offered_price != null ? (
        <p className="tabular-nums">
          <span className="text-muted">{buying ? "Your price" : "Buyer's price"} </span>
          <strong className="text-lg">{formatNaira(card.offered_price)}</strong>
          {card.quantity > 1 && <span className="text-muted"> each</span>}
          <span className="text-muted ml-2 line-through">{formatNaira(card.list_price)}</span>
        </p>
      ) : (
        <p className="text-muted">Listed at {formatNaira(card.list_price)}</p>
      )}
      {card.instalments && (
        <p className="text-muted text-xs">
          {kind === "quote" || card.from_seller
            ? `Can pay in 2 parts (${card.min_first_percent ? `at least ${card.min_first_percent}% first, ` : ""}balance in ${card.balance_due_days} days)`
            : "Asks to pay in 2 parts"}
        </p>
      )}
      {kind === "quote" && card.preorder && card.lead_time_days && (
        <p className="text-muted text-xs">Ships in about {card.lead_time_days} days</p>
      )}
      {card.note && <p className="bg-surface-muted rounded-md px-2 py-1.5">{card.note}</p>}
      {card.alternative && (
        <Link href={`/products/${card.alternative.slug}`} className="text-primary font-medium">
          Try instead: {card.alternative.title}
        </Link>
      )}
      {card.expires_at && ["pending", "open", "active"].includes(status) && (
        <p className="text-muted text-xs">Expires {deadline(card.expires_at)}</p>
      )}
      {action.error && !open && (
        <p role="alert" className="text-danger text-xs">
          {messageOf(action.error)}
        </p>
      )}

      <div className="flex flex-wrap gap-2 empty:hidden">
        {kind === "request" && status === "pending" && selling && card.preorder && (
          <Button size="sm" onClick={() => setOpen("reply_request")}>
            Reply to request
          </Button>
        )}
        {kind === "request" && status === "pending" && selling && !card.preorder && (
          <>
            <Button size="sm" onClick={() => setOpen("confirm")}>
              Approve
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setOpen("decline_request")}>
              Decline
            </Button>
          </>
        )}
        {kind === "request" && status === "pending" && buying && (
          <Button
            size="sm"
            variant="ghost"
            loading={action.isPending}
            onClick={() => action.mutate({ type: "cancel_request" })}
          >
            Cancel request
          </Button>
        )}
        {kind === "offer" && status === "open" && side && !myOffer && selling && (
          <Button size="sm" onClick={() => setOpen("reply_offer")}>
            Reply to offer
          </Button>
        )}
        {kind === "offer" && status === "open" && side && !myOffer && !selling && (
          <>
            <Button
              size="sm"
              loading={action.isPending}
              onClick={() => action.mutate({ type: "accept", body: { instalments: false } })}
            >
              Accept
            </Button>
            {(card.round ?? 1) < MAX_ROUNDS && (
              <Button size="sm" variant="secondary" onClick={() => setOpen("counter")}>
                Counter
              </Button>
            )}
            <Button size="sm" variant="ghost" onClick={() => action.mutate({ type: "decline" })}>
              Decline
            </Button>
          </>
        )}
        {kind === "offer" && status === "open" && side && myOffer && (
          <Button
            size="sm"
            variant="ghost"
            loading={action.isPending}
            onClick={() => action.mutate({ type: "withdraw" })}
          >
            Withdraw offer
          </Button>
        )}
        {kind === "quote" && buying && status === "active" && (
          <>
            <Link href={`/checkout/quote/${card.id}`} className={buttonVariants({ size: "sm" })}>
              Pay now
            </Link>
            {card.can_offer && card.variant_id && (
              <Button size="sm" variant="secondary" onClick={() => setOpen("quote_offer")}>
                Make an offer
              </Button>
            )}
            <Button
              size="sm"
              variant="ghost"
              loading={action.isPending}
              onClick={() => action.mutate({ type: "dismiss_quote" })}
            >
              No thanks
            </Button>
          </>
        )}
        {kind === "quote" && buying && card.order_id && (
          <Link
            href={`/account/orders/${card.order_id}`}
            className={buttonVariants({ size: "sm", variant: "secondary" })}
          >
            {status === "used" ? "View order" : "Finish payment"}
          </Link>
        )}
        {kind === "quote" && selling && status === "used" && (
          <Link href="/seller/orders" className={buttonVariants({ size: "sm" })}>
            View orders
          </Link>
        )}
      </div>

      {open === "reply_request" && <ReplyRequestDialog card={card} onClose={close} />}
      {open === "confirm" && <ConfirmRequestDialog card={card} onClose={close} />}
      {open === "decline_request" && <DeclineRequestDialog card={card} onClose={close} />}
      {open === "counter" && <CounterDialog card={card} onClose={close} />}
      {open === "reply_offer" && (
        <ReplyOfferDialog card={card} canCounter={(card.round ?? 1) < MAX_ROUNDS} onClose={close} />
      )}
      {open === "quote_offer" && <QuoteOfferDialog card={card} onClose={close} />}
    </article>
  );
}
