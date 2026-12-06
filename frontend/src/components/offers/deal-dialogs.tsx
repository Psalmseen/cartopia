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

const FIRST_CHOICES = [60, 65, 70, 75, 80, 85, 90];

/** A choice among a few options, each its own radio, with room for details under the chosen one. */
function Choice<T extends string>({
  legend,
  value,
  onChange,
  options,
}: {
  legend: string;
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: ReactNode; hint?: ReactNode; extra?: ReactNode }[];
}) {
  return (
    <fieldset className="border-border flex flex-col gap-2 rounded-md border p-3">
      <legend className="px-1 text-sm font-medium">{legend}</legend>
      {options.map((o) => (
        <div key={o.value} className="flex flex-col gap-2">
          <label className="flex items-start gap-2 text-sm">
            <input
              type="radio"
              className="mt-0.5 size-4 accent-[var(--primary)]"
              checked={value === o.value}
              onChange={() => onChange(o.value)}
            />
            <span>
              {o.label}
              {o.hint && <span className="text-muted block text-xs">{o.hint}</span>}
            </span>
          </label>
          {value === o.value && o.extra}
        </div>
      ))}
    </fieldset>
  );
}

type Terms = { allow: boolean; days: string; first: string };
const startTerms = (): Terms => ({ allow: true, days: "14", first: "60" });

/** Paying in two parts: allow it (with when the balance is due and the smallest first payment) or
 *  don't. Only asked when the buyer asked for it. */
function InstalmentChoice({ terms, set }: { terms: Terms; set: (t: Terms) => void }) {
  return (
    <Choice
      legend="Paying in two parts (the buyer asked for this)"
      value={terms.allow ? "yes" : "no"}
      onChange={(v) => set({ ...terms, allow: v === "yes" })}
      options={[
        {
          value: "yes",
          label: "Allow it",
          hint: "You ship only after the balance is paid.",
          extra: (
            <div className="grid gap-3 pl-6 sm:grid-cols-2">
              <Field label="Smallest first payment">
                <Select
                  value={terms.first}
                  onChange={(e) => set({ ...terms, first: e.target.value })}
                >
                  {FIRST_CHOICES.map((n) => (
                    <option key={n} value={n}>
                      {n}%
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Balance due after (days)" hint="1 to 30">
                <Input
                  inputMode="numeric"
                  value={terms.days}
                  onChange={(e) => set({ ...terms, days: e.target.value.replace(/\D/g, "") })}
                />
              </Field>
            </div>
          ),
        },
        { value: "no", label: "Don't allow it", hint: "They pay the full price." },
      ]}
    />
  );
}

const termsBody = (terms: Terms) => ({
  instalments: terms.allow,
  balance_due_days: terms.allow ? Number(terms.days) || null : null,
  min_first_percent: terms.allow ? Number(terms.first) : null,
});

const termsWords = (asked: boolean, terms: Terms) =>
  !asked
    ? ""
    : terms.allow
      ? `, paying in 2 parts allowed (at least ${terms.first}% first)`
      : ", paying in 2 parts not allowed";

/** The seller's single reply to a pre-order request: is it available, at what price, and may the
 *  buyer pay in two parts. Each is decided on its own. */
export function ReplyRequestDialog({ card, onClose }: Props) {
  const action = useDealAction(card.id);
  const { data } = useSellerProducts("active", "");
  const offered = card.offered_price ?? null;
  const [available, setAvailable] = useState<"yes" | "no">("yes");
  const [priceMode, setPriceMode] = useState<"theirs" | "mine">(offered ? "theirs" : "mine");
  const [price, setPrice] = useState<number | null>(offered ? null : (card.list_price ?? null));
  const [terms, setTerms] = useState<Terms>(startTerms);
  const [lead, setLead] = useState("");
  const [reason, setReason] = useState("");
  const [alternative, setAlternative] = useState("");
  const asked = !!card.instalments;
  const finalPrice = priceMode === "theirs" && offered ? offered : price;
  const yes = available === "yes";
  const invalid = yes && (!finalPrice || (priceMode === "mine" && !!offered && price === offered));
  const summary = yes
    ? `Available at ${finalPrice ? formatNaira(finalPrice) : "…"}${termsWords(asked, terms)}`
    : "Not available";

  return (
    <Shell
      title="Reply to this request"
      description={`${card.quantity} × ${card.title}. Decide each part on its own.`}
      submit="Send reply"
      disabled={invalid}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        yes
          ? action.mutate(
              {
                type: "confirm",
                body: {
                  unit_price: finalPrice!,
                  lead_time_days: lead ? Number(lead) : null,
                  ...(asked
                    ? termsBody(terms)
                    : { instalments: false, balance_due_days: null, min_first_percent: null }),
                },
              },
              { onSuccess: onClose },
            )
          : action.mutate(
              {
                type: "decline_request",
                body: { reason: reason.trim() || null, alternative_slug: alternative || null },
              },
              { onSuccess: onClose },
            )
      }
    >
      <Choice
        legend="Is it available?"
        value={available}
        onChange={setAvailable}
        options={[
          { value: "yes", label: "Yes, I can get it" },
          { value: "no", label: "No, it isn't available" },
        ]}
      />
      {yes ? (
        <>
          <Choice
            legend="Price"
            value={priceMode}
            onChange={setPriceMode}
            options={
              offered
                ? [
                    {
                      value: "theirs",
                      label: `Accept their price, ${formatNaira(offered)}`,
                      hint: `Listed at ${formatNaira(card.list_price)}`,
                    },
                    {
                      value: "mine",
                      label: "Name my own price",
                      extra: (
                        <div className="pl-6">
                          <Field
                            label="Your price per unit"
                            error={price && price === offered ? "That's their price" : undefined}
                          >
                            <MoneyInput value={price} onChange={setPrice} />
                          </Field>
                        </div>
                      ),
                    },
                  ]
                : [
                    {
                      value: "mine",
                      label: "Price per unit",
                      hint: `Listed at ${formatNaira(card.list_price)}`,
                      extra: (
                        <div className="pl-6">
                          <MoneyInput value={price} onChange={setPrice} />
                        </div>
                      ),
                    },
                  ]
            }
          />
          {asked && <InstalmentChoice terms={terms} set={setTerms} />}
          <Field label="Days until you can ship" optional hint="Leave empty to use your listing">
            <Input
              inputMode="numeric"
              value={lead}
              onChange={(e) => setLead(e.target.value.replace(/\D/g, ""))}
            />
          </Field>
        </>
      ) : (
        <>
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
        </>
      )}
      <p role="status" className="bg-surface-muted rounded-md px-3 py-2 text-sm">
        You&apos;ll tell the buyer: <strong>{summary}</strong>
      </p>
    </Shell>
  );
}

/** An instalment request on an item that is in stock: approve it, or decline it separately. */
export function ConfirmRequestDialog({ card, onClose }: Props) {
  const action = useDealAction(card.id);
  const [price, setPrice] = useState<number | null>(card.list_price ?? null);
  const [terms, setTerms] = useState<Terms>(startTerms);
  return (
    <Shell
      title="Approve paying in two parts"
      description={`${card.quantity} × ${card.title}. The price you give is held for the buyer.`}
      submit="Send quote"
      disabled={!price}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          {
            type: "confirm",
            body: {
              unit_price: price!,
              lead_time_days: null,
              ...termsBody({ ...terms, allow: true }),
            },
          },
          { onSuccess: onClose },
        )
      }
    >
      <Field label="Price per unit" hint={`Listed at ${formatNaira(card.list_price)}`}>
        <MoneyInput value={price} onChange={setPrice} />
      </Field>
      <InstalmentChoice
        terms={{ ...terms, allow: true }}
        set={(t) => setTerms({ ...t, allow: true })}
      />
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

/** The buyer countering a seller's offer. */
export function CounterDialog({ card, onClose }: Props) {
  const action = useDealAction(card.id);
  const [amount, setAmount] = useState<number | null>(null);
  const [instalments, setInstalments] = useState(card.instalments ?? false);
  return (
    <Shell
      title="Counter-offer"
      description={`The seller offered ${formatNaira(card.unit_price)} each.`}
      submit="Send counter-offer"
      disabled={!amount}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() =>
        action.mutate(
          { type: "counter", body: { amount: amount!, instalments, balance_due_days: null } },
          { onSuccess: onClose },
        )
      }
    >
      <Field label="Your price per unit" hint={`Listed at ${formatNaira(card.list_price)}`}>
        <MoneyInput value={amount} onChange={setAmount} />
      </Field>
      <label className="flex items-center gap-2 text-sm">
        <input
          type="checkbox"
          className="size-4 accent-[var(--primary)]"
          checked={instalments}
          onChange={(e) => setInstalments(e.target.checked)}
        />
        Ask to pay in two parts
      </label>
    </Shell>
  );
}

/** The seller's single reply to a buyer's offer: accept the price, counter it, or decline, and
 *  separately decide on paying in two parts. */
export function ReplyOfferDialog({ card, onClose, canCounter }: Props & { canCounter: boolean }) {
  const action = useDealAction(card.id);
  const [decision, setDecision] = useState<"accept" | "counter" | "decline">("accept");
  const [amount, setAmount] = useState<number | null>(null);
  const [terms, setTerms] = useState<Terms>(startTerms);
  const asked = !!card.instalments;
  const priceWords =
    decision === "accept"
      ? `Accept ${formatNaira(card.unit_price)}`
      : decision === "counter"
        ? `Counter at ${amount ? formatNaira(amount) : "…"}`
        : "Decline the offer";
  const summary = decision === "decline" ? priceWords : priceWords + termsWords(asked, terms);

  return (
    <Shell
      title={`Reply to the ${formatNaira(card.unit_price)} offer`}
      description={`${card.quantity} × ${card.title}, listed at ${formatNaira(card.list_price)}.`}
      submit="Send reply"
      disabled={decision === "counter" && (!amount || amount === card.unit_price)}
      loading={action.isPending}
      error={action.error}
      onClose={onClose}
      onSubmit={() => {
        const grant = asked
          ? termsBody(terms)
          : { instalments: false, balance_due_days: null, min_first_percent: null };
        if (decision === "decline") action.mutate({ type: "decline" }, { onSuccess: onClose });
        else if (decision === "accept")
          action.mutate({ type: "accept", body: grant }, { onSuccess: onClose });
        else
          action.mutate(
            { type: "counter", body: { amount: amount!, ...grant } },
            { onSuccess: onClose },
          );
      }}
    >
      <Choice
        legend="The price"
        value={decision}
        onChange={setDecision}
        options={[
          { value: "accept", label: `Accept ${formatNaira(card.unit_price)} each` },
          ...(canCounter
            ? [
                {
                  value: "counter" as const,
                  label: "Counter with a different price",
                  extra: (
                    <div className="pl-6">
                      <Field
                        label="Your price per unit"
                        error={
                          amount && amount === card.unit_price ? "That's their price" : undefined
                        }
                      >
                        <MoneyInput value={amount} onChange={setAmount} />
                      </Field>
                    </div>
                  ),
                },
              ]
            : []),
          { value: "decline", label: "Decline the offer" },
        ]}
      />
      {asked && decision !== "decline" && <InstalmentChoice terms={terms} set={setTerms} />}
      <p role="status" className="bg-surface-muted rounded-md px-3 py-2 text-sm">
        You&apos;ll tell the buyer: <strong>{summary}</strong>
      </p>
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
