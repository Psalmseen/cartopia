"use client";

import { Check, HandCoins, Wallet } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import type { Schemas } from "@/lib/api/client";
import { messageOf } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { useHostStore } from "@/lib/host-store";
import { useStartDeal } from "@/lib/deals";
import { formatNaira } from "@/lib/money";
import { setPersona } from "@/lib/persona";
import { marketplaceUrl } from "@/lib/storefront-host";

type Product = Schemas["PublicProductOut"];
type Variant = Schemas["PublicVariant"];
type Kind = "ask" | "offer" | "instalments";
type Props = { product: Product; variant: Variant | undefined; storefront?: string };

const LABEL = {
  ask: { icon: Check, button: "Check availability", title: "Check availability" },
  offer: { icon: HandCoins, button: "Make an offer", title: "Make an offer" },
  instalments: { icon: Wallet, button: "Ask to pay in 2 parts", title: "Pay in 2 parts" },
};

function kinds(p: Product): Kind[] {
  // A pre-order asks everything at once: availability, a price and paying in two parts.
  if (p.fulfilment_type === "on_request") return ["ask"];
  const list: Kind[] = [];
  if (p.is_negotiable) list.push("offer");
  if (p.allow_instalments) list.push("instalments");
  return list;
}

/** Check availability, make an offer or ask to pay in two parts: each starts in the chat. */
export function ProductDeals({ product, variant, storefront }: Props) {
  const router = useRouter();
  const params = useSearchParams();
  const { data: me } = useMe();
  const hostStore = useHostStore();
  // On a store's own subdomain the buyer signs in and asks right there.
  const here = !storefront || !!hostStore;
  const [chosen, setChosen] = useState<Kind | null>(null);
  const [dismissed, setDismissed] = useState(false);
  // Arriving from a storefront or from sign-in with ?deal=… opens that dialog.
  let asked = params.get("deal") as Kind | null;
  // An older "make an offer" link to a pre-order opens the combined request.
  if (asked === "offer" && product.fulfilment_type === "on_request") asked = "ask";
  const linked = !dismissed && me && asked && kinds(product).includes(asked) ? asked : null;
  const open = here ? (chosen ?? linked) : null;
  const target = product.variants.find((v) => v.id === params.get("variant")) ?? variant;

  const path = (kind: Kind) =>
    `/products/${product.slug}?deal=${kind}${variant ? `&variant=${variant.id}` : ""}`;

  return (
    <>
      {kinds(product).map((kind) => {
        const { icon: Icon, button } = LABEL[kind];
        const look = {
          size: "lg",
          variant: kind === "ask" ? "primary" : "secondary",
        } as const;
        const content = (
          <>
            <Icon aria-hidden /> {button}
          </>
        );
        // Chats and quotes live on the marketplace, where the buyer is signed in.
        return !here ? (
          <a key={kind} href={marketplaceUrl(path(kind))} className={buttonVariants(look)}>
            {content}
          </a>
        ) : (
          <Button
            key={kind}
            {...look}
            disabled={!variant}
            onClick={() => {
              if (!me) router.push(`/login?next=${encodeURIComponent(path(kind))}`);
              else setChosen(kind);
            }}
          >
            {content}
          </Button>
        );
      })}
      {open && target && (
        <DealDialog
          key={open}
          kind={open}
          product={product}
          variant={target}
          onClose={() => {
            setChosen(null);
            setDismissed(true);
          }}
        />
      )}
    </>
  );
}

function DealDialog({
  kind,
  product,
  variant,
  onClose,
}: {
  kind: Kind;
  product: Product;
  variant: Variant;
  onClose: () => void;
}) {
  const router = useRouter();
  const start = useStartDeal();
  const [quantity, setQuantity] = useState("1");
  const [amount, setAmount] = useState<number | null>(null);
  const [instalments, setInstalments] = useState(kind === "instalments");
  const [note, setNote] = useState("");
  const count = Number(quantity);
  const canName = kind === "ask" && product.is_negotiable;
  const tooHigh = canName && !!amount && amount > variant.price;
  const valid = count >= 1 && count <= 100 && (kind !== "offer" || !!amount) && !tooHigh;
  const options = Object.values(variant.option_values).join(" / ");

  const submit = () =>
    start.mutate(
      kind === "offer"
        ? {
            kind: "offer",
            body: { variant_id: variant.id, quantity: count, amount: amount!, instalments },
          }
        : {
            kind: "request",
            body: {
              variant_id: variant.id,
              quantity: count,
              instalments,
              note: note.trim() || null,
              offered_price: canName ? amount : null,
            },
          },
      {
        onSuccess: (deal) => {
          setPersona("buyer");
          router.push(`/inbox/${deal.conversation_id}`);
        },
      },
    );

  return (
    <Dialog
      open
      onClose={onClose}
      title={LABEL[kind].title}
      description={`${product.title}${options ? ` (${options})` : ""} · listed at ${formatNaira(variant.price)}`}
    >
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) submit();
        }}
      >
        {start.error && <Alert tone="danger">{messageOf(start.error)}</Alert>}
        <Field label="Quantity">
          <Input
            inputMode="numeric"
            value={quantity}
            onChange={(e) => setQuantity(e.target.value.replace(/\D/g, ""))}
          />
        </Field>
        {kind === "offer" && (
          <Field label="Your price per unit">
            <MoneyInput value={amount} onChange={setAmount} />
          </Field>
        )}
        {canName && (
          <Field
            label="Your price per unit"
            optional
            hint="Leave empty to ask at the listed price"
            error={tooHigh ? "That's above the listed price" : undefined}
          >
            <MoneyInput value={amount} onChange={setAmount} />
          </Field>
        )}
        {kind !== "instalments" && product.allow_instalments && (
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
        {kind !== "offer" && (
          <Field label="Note to the seller" optional>
            <Textarea maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
        )}
        <p className="text-muted text-xs">
          {kind === "offer"
            ? "The seller can accept, counter or decline. If you agree, the price is held for you."
            : instalments
              ? "If the seller agrees, you pay at least 60% first and the rest by the date they set."
              : canName
                ? "The seller confirms availability and price in one reply. You can still make an offer on their price before paying."
                : "The seller confirms the price and timing, then you decide whether to pay."}
        </p>
        <Button type="submit" size="lg" disabled={!valid} loading={start.isPending}>
          {kind === "offer" ? "Send offer" : "Send request"}
        </Button>
      </form>
    </Dialog>
  );
}
