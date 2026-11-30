"use client";

import { useState, type ReactNode } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Select, Textarea } from "@/components/ui/input";
import { MoneyInput } from "@/components/ui/money-input";
import { REMEDY, type Dispute, type DisputeAction, type Remedy } from "@/lib/disputes";
import { formatNaira } from "@/lib/money";

type Props = {
  dispute: Dispute;
  loading: boolean;
  error: string | null;
  onClose: () => void;
  run: (action: DisputeAction) => void;
};

function Frame({
  title,
  description,
  error,
  onClose,
  children,
}: {
  title: string;
  description?: ReactNode;
  error: string | null;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Dialog open onClose={onClose} title={title} description={description}>
      {error && <Alert tone="danger">{error}</Alert>}
      {children}
    </Dialog>
  );
}

export function ProposeDialog({ dispute: d, loading, error, onClose, run }: Props) {
  const [remedy, setRemedy] = useState<Remedy>(
    d.reason === "not_delivered" ? "replacement" : "partial_refund",
  );
  const [amount, setAmount] = useState<number | null>(null);
  const [note, setNote] = useState("");
  const partial = remedy === "partial_refund";
  const ready = note.trim().length >= 5 && (!partial || (!!amount && amount < d.claim_amount));
  return (
    <Frame
      title="Make an offer"
      description="The buyer can accept it, or ask Cartopia to decide."
      error={error}
      onClose={onClose}
    >
      <Field label="Offer">
        <Select value={remedy} onChange={(e) => setRemedy(e.target.value as Remedy)}>
          {d.reason !== "not_delivered" && (
            <option value="partial_refund">{REMEDY.partial_refund}</option>
          )}
          <option value="replacement">{REMEDY.replacement}</option>
        </Select>
      </Field>
      {partial && (
        <Field label="Amount to refund" hint={`Less than ${formatNaira(d.claim_amount)}`}>
          <MoneyInput value={amount} onChange={setAmount} />
        </Field>
      )}
      <Field label="Message to the buyer" hint="At least 5 characters">
        <Textarea maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <Button
        disabled={!ready}
        loading={loading}
        onClick={() =>
          run({
            type: "propose",
            body: { remedy, amount: partial ? amount : null, note: note.trim() },
          })
        }
      >
        Send offer
      </Button>
    </Frame>
  );
}

export function ReplacementDialog({ loading, error, onClose, run }: Props) {
  const [carrier, setCarrier] = useState("");
  const [tracking, setTracking] = useState("");
  return (
    <Frame title="Replacement sent" error={error} onClose={onClose}>
      <Field label="Courier or rider" optional>
        <Input maxLength={80} value={carrier} onChange={(e) => setCarrier(e.target.value)} />
      </Field>
      <Field label="Tracking number" optional>
        <Input maxLength={80} value={tracking} onChange={(e) => setTracking(e.target.value)} />
      </Field>
      <Button
        loading={loading}
        onClick={() =>
          run({
            type: "send_replacement",
            body: { carrier: carrier.trim() || null, tracking_number: tracking.trim() || null },
          })
        }
      >
        Confirm sent
      </Button>
    </Frame>
  );
}

export function RulingDialog({ dispute: d, loading, error, onClose, run }: Props) {
  const [winner, setWinner] = useState<"" | "buyer" | "seller">("");
  const missing = d.reason === "not_delivered";
  const [remedy, setRemedy] = useState<Remedy>(missing ? "refund" : "return_refund");
  const [amount, setAmount] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const partial = winner === "buyer" && remedy === "partial_refund";
  const ready =
    !!winner && reason.trim().length >= 5 && (!partial || (!!amount && amount < d.claim_amount));
  return (
    <Frame
      title="Decide this report"
      description="Both sides see your reason. This can't be undone."
      error={error}
      onClose={onClose}
    >
      <Field label="Decide for">
        <Select value={winner} onChange={(e) => setWinner(e.target.value as "buyer" | "seller")}>
          <option value="">Choose</option>
          <option value="buyer">The buyer</option>
          <option value="seller">The seller</option>
        </Select>
      </Field>
      {winner === "buyer" && !missing && (
        <Field label="Remedy">
          <Select value={remedy} onChange={(e) => setRemedy(e.target.value as Remedy)}>
            {(["return_refund", "refund", "partial_refund"] as const).map((r) => (
              <option key={r} value={r}>
                {REMEDY[r]}
              </option>
            ))}
          </Select>
        </Field>
      )}
      {winner === "buyer" && missing && (
        <p className="text-muted text-sm">The whole order is refunded.</p>
      )}
      {partial && (
        <Field label="Amount to refund" hint={`Less than ${formatNaira(d.claim_amount)}`}>
          <MoneyInput value={amount} onChange={setAmount} />
        </Field>
      )}
      <Field label="Reason for your decision" hint="At least 5 characters">
        <Textarea maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <Button
        disabled={!ready}
        loading={loading}
        onClick={() =>
          run({
            type: "resolve",
            body: {
              buyer_wins: winner === "buyer",
              remedy: winner === "buyer" ? remedy : null,
              amount: partial ? amount : null,
              reason: reason.trim(),
            },
          })
        }
      >
        Confirm decision
      </Button>
    </Frame>
  );
}
