"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { messageOf } from "@/lib/api/errors";
import { useSellerProducts } from "@/lib/catalog";
import { useDealAction, useStartDeal, type DealCard } from "@/lib/deals";
import { formatNaira } from "@/lib/money";

type Props = { card: DealCard; onClose: () => void };

function Shell({
  title,
  description,
  submit,
  disabled,
  loading,
  error,
  onSubmit,
  onClose,
  children,
}: {
  title: string;
  description?: ReactNode;
  submit: string;
  disabled?: boolean;
  loading: boolean;
  error: unknown;
  onSubmit: () => void;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog open onClose={onClose} title={title} description={description}>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (!disabled) onSubmit();
        }}
      >
        {!!error && <Alert tone="danger">{messageOf(error)}</Alert>}
        {children}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Back
          </Button>
          <Button type="submit" disabled={disabled} loading={loading}>
            {submit}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}

/** The seller's choice to let this buyer pay in two parts, and by when. */
function Instalments({
  approved,
  setApproved,
  days,
  setDays,
}: {
  approved: boolean;
  setApproved: (v: boolean) => void;
  days: string;
  setDays: (v: string) => void;
}) {
  return (
    <div className="border-border flex flex-col gap-3 rounded-md border p-3">
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-0.5 size-4 accent-[var(--primary)]"
          checked={approved}
          onChange={(e) => setApproved(e.target.checked)}
        />
        <span>
          Let them pay in two parts
          <span className="text-muted block text-xs">
            At least 60% now. You ship only after the balance is paid.
          </span>
        </span>
      </label>
      {approved && (
        <Field label="Balance due after (days)" hint="1 to 30">
          <Input
            inputMode="numeric"
            value={days}
            onChange={(e) => setDays(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
      )}
    </div>
  );
}

export function ConfirmRequestDialog({
  card,
  onClose,
  otherPrice = false,
}: Props & { otherPrice?: boolean }) {
  const action = useDealAction(card.id);
  // "Available at another price": yes to the item, no to the price the buyer proposed.
  const [price, setPrice] = useState<number | null>(
    otherPrice ? null : (card.offered_price ?? card.list_price ?? null),
  );
  const [lead, setLead] = useState("");
  const [approved, setApproved] = useState(card.instalments ?? false);
  const [days, setDays] = useState("14");
  // An in-stock item only gets here to ask for instalments.
  const mustApprove = !card.preorder && !approved;
  return (
    <Shell
      title={
        otherPrice
          ? "Available at your price"
          : card.preorder
            ? "Confirm it's available"
            : "Approve instalments"
      }
      description={`${card.quantity} × ${card.title}. The price you give is held for the buyer.`}
      submit={otherPrice ? "Send my price" : "Send quote"}
      disabled={!price || mustApprove || (otherPrice && price === card.offered_price)}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          {
            type: "confirm",
            body: {
              unit_price: price!,
              lead_time_days: lead ? Number(lead) : null,
              instalments: approved,
              balance_due_days: approved ? Number(days) || null : null,
            },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Field
        label={otherPrice ? "Your price per unit" : "Price per unit"}
        hint={
          card.offered_price != null
            ? `The buyer proposed ${formatNaira(card.offered_price)}${otherPrice ? ", which you are not accepting" : ""}. Listed at ${formatNaira(card.list_price)}.`
            : `Listed at ${formatNaira(card.list_price)}`
        }
      >
        <MoneyInput value={price} onChange={setPrice} />
      </Field>
      {card.preorder && (
        <Field label="Days until you can ship" optional hint="Leave empty to use your listing">
          <Input
            inputMode="numeric"
            value={lead}
            onChange={(e) => setLead(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
      )}
      {card.instalments && (
        <Instalments approved={approved} setApproved={setApproved} days={days} setDays={setDays} />
      )}
    </Shell>
  );
}

export function DeclineRequestDialog({ card, onClose }: Props) {
  const action = useDealAction(card.id);
  const { data } = useSellerProducts("active", "");
  const [reason, setReason] = useState("");
  const [alternative, setAlternative] = useState("");
  return (
    <Shell
      title="Not available"
      submit="Send reply"
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          {
            type: "decline_request",
            body: { reason: reason.trim() || null, alternative_slug: alternative || null },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Field label="Message to the buyer" optional>
        <Textarea maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Field label="Suggest another of your products" optional>
        <Select value={alternative} onChange={(e) => setAlternative(e.target.value)}>
          <option value="">No suggestion</option>
          {data?.items
            .filter((p) => p.slug !== card.product.slug)
            .map((p) => (
              <option key={p.id} value={p.slug}>
                {p.title}
              </option>
            ))}
        </Select>
      </Field>
    </Shell>
  );
}

export function CounterDialog({ card, seller, onClose }: Props & { seller: boolean }) {
  const action = useDealAction(card.id);
  const [amount, setAmount] = useState<number | null>(null);
  const [instalments, setInstalments] = useState(card.instalments ?? false);
  const [days, setDays] = useState("14");
  return (
    <Shell
      title="Counter-offer"
      description={`${card.from_seller ? "The seller" : "The buyer"} offered ${formatNaira(card.unit_price)} each.`}
      submit="Send counter-offer"
      disabled={!amount}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          {
            type: "counter",
            body: {
              amount: amount!,
              instalments,
              balance_due_days: seller && instalments ? Number(days) || null : null,
            },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Field label="Your price per unit" hint={`Listed at ${formatNaira(card.list_price)}`}>
        <MoneyInput value={amount} onChange={setAmount} />
      </Field>
      {seller ? (
        card.instalments && (
          <Instalments
            approved={instalments}
            setApproved={setInstalments}
            days={days}
            setDays={setDays}
          />
        )
      ) : (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-[var(--primary)]"
            checked={instalments}
            onChange={(e) => setInstalments(e.target.checked)}
          />
          Ask to pay in two parts
        </label>
      )}
    </Shell>
  );
}

/** A seller accepting an offer that asks for instalments decides that part too. */
export function AcceptOfferDialog({ card, onClose }: Props) {
  const action = useDealAction(card.id);
  const [approved, setApproved] = useState(true);
  const [days, setDays] = useState("14");
  return (
    <Shell
      title={`Accept ${formatNaira(card.unit_price)} each?`}
      description="The buyer gets a quote at this price."
      submit="Accept offer"
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          {
            type: "accept",
            body: {
              instalments: approved,
              balance_due_days: approved ? Number(days) || null : null,
            },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Instalments approved={approved} setApproved={setApproved} days={days} setDays={setDays} />
    </Shell>
  );
}

/** The buyer haggling over the price a seller confirmed for a pre-order. */
export function QuoteOfferDialog({ card, onClose }: Props) {
  const start = useStartDeal();
  const [amount, setAmount] = useState<number | null>(null);
  const [instalments, setInstalments] = useState(card.instalments ?? false);
  const tooHigh = !!amount && amount >= (card.unit_price ?? 0);
  return (
    <Shell
      title="Make an offer"
      description={`The seller's price is ${formatNaira(card.unit_price)} each. You can still pay it if they say no.`}
      submit="Send offer"
      disabled={!amount || tooHigh}
      loading={start.isPending}
      error={start.error}
      onClose={onClose}
      onSubmit={() =>
        start.mutate(
          {
            kind: "offer",
            body: {
              variant_id: card.variant_id!,
              quantity: card.quantity,
              amount: amount!,
              instalments,
            },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Field
        label="Your price per unit"
        error={tooHigh ? "Offer less than the seller's price" : undefined}
      >
        <MoneyInput value={amount} onChange={setAmount} />
      </Field>
      {card.instalments && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="size-4 accent-[var(--primary)]"
            checked={instalments}
            onChange={(e) => setInstalments(e.target.checked)}
          />
          Ask to pay in two parts
        </label>
      )}
    </Shell>
  );
}
