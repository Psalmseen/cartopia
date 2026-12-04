"use client";

import { Check, Copy, Paperclip } from "lucide-react";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import {
  receiptUrl,
  useAddReceipt,
  useManualPayouts,
  useMarkPaid,
  usePayoutHistory,
  useRetryPayout,
} from "@/lib/manual-payouts";
import { formatNaira } from "@/lib/money";
import { shortWhen } from "@/lib/time";

export default function ManualPayoutsPage() {
  const { data, error } = useManualPayouts();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  const of = (state: string) => data.filter((p) => p.state === state);
  const waiting = of("waiting");
  const stuck = of("needs_account");
  const failed = of("failed");

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Payouts to pay by hand</h1>
        <p className="text-muted text-sm">
          Send each amount from your bank to the account shown, then press Mark as paid. The seller
          is told only when you do.
        </p>
      </div>
      {waiting.length === 0 && stuck.length === 0 && failed.length === 0 ? (
        <Alert tone="info">Nobody is waiting to be paid.</Alert>
      ) : (
        waiting.map((p) => <Waiting key={p.id} p={p} />)
      )}
      {stuck.length > 0 && (
        <section aria-label="Waiting for a bank account" className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">Waiting for the seller&apos;s bank account</h2>
          <p className="text-muted text-sm">
            These are due, but the seller hasn&apos;t added a bank account. Ask them to add it under
            Payouts in their seller area. You are emailed as soon as they do.
          </p>
          <ul className="divide-border divide-y text-sm">
            {stuck.map((p) => (
              <li key={p.id} className="flex flex-wrap items-center gap-3 py-2">
                <span className="min-w-0 flex-1">
                  {p.store_name} · {p.order_number}
                  <span className="text-muted block text-xs">{p.seller_email}</span>
                </span>
                <span className="font-medium">{formatNaira(p.amount)}</span>
                <Badge tone="warning">Needs bank account</Badge>
              </li>
            ))}
          </ul>
        </section>
      )}
      {failed.length > 0 && (
        <section aria-label="Failed through Paystack" className="flex flex-col gap-2">
          <h2 className="text-lg font-semibold">Failed through Paystack</h2>
          <p className="text-muted text-sm">
            Paystack could not send these. Retry moves each one to this list to pay by hand, once
            the seller has re-entered their bank account.
          </p>
          <ul className="divide-border divide-y text-sm">
            {failed.map((p) => (
              <Failed key={p.id} p={p} />
            ))}
          </ul>
        </section>
      )}
      <History />
    </div>
  );
}

type Row = NonNullable<ReturnType<typeof useManualPayouts>["data"]>[number];

function Waiting({ p }: { p: Row }) {
  const mark = useMarkPaid();
  const [reference, setReference] = useState("");
  const [receipt, setReceipt] = useState<File | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  const copy = async (label: string, value: string) => {
    await navigator.clipboard.writeText(value).catch(() => {});
    setCopied(label);
    setTimeout(() => setCopied(null), 1500);
  };

  return (
    <Card>
      <CardContent className="flex flex-col gap-3 pt-5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <p className="font-semibold">
            {p.store_name} <span className="text-muted font-normal">· {p.order_number}</span>
          </p>
          <p className="text-xl font-bold">{formatNaira(p.amount)}</p>
        </div>
        <dl className="grid gap-x-6 gap-y-1 text-sm sm:grid-cols-[auto_1fr]">
          <dt className="text-muted">Bank</dt>
          <dd>{p.bank_name}</dd>
          <dt className="text-muted">Account name</dt>
          <dd>{p.account_name}</dd>
          <dt className="text-muted">Account number</dt>
          <dd className="flex items-center gap-2 font-mono">
            {p.account_number ?? "Missing: ask the seller to re-enter it"}
            {p.account_number && (
              <Button
                size="sm"
                variant="ghost"
                aria-label="Copy account number"
                onClick={() => copy("number", p.account_number!)}
              >
                {copied === "number" ? <Check aria-hidden /> : <Copy aria-hidden />}
              </Button>
            )}
          </dd>
        </dl>
        <p className="text-muted text-xs">Waiting since {shortWhen(p.created_at)}</p>
        {mark.error && <Alert tone="danger">{messageOf(mark.error)}</Alert>}
        <form
          className="flex flex-wrap items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            mark.mutate({ id: p.id, reference, receipt });
          }}
        >
          <Input
            aria-label="Your bank's reference (optional)"
            placeholder="Your bank's reference (optional)"
            maxLength={120}
            className="max-w-xs"
            value={reference}
            onChange={(e) => setReference(e.target.value)}
          />
          <Button type="submit" loading={mark.isPending}>
            Mark as paid
          </Button>
          <label className="text-muted flex w-full cursor-pointer items-center gap-2 text-sm">
            <Paperclip className="size-4" aria-hidden />
            <span>{receipt ? receipt.name : "Attach your receipt (photo or PDF, optional)"}</span>
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp,application/pdf"
              aria-label="Receipt"
              className="sr-only"
              onChange={(e) => setReceipt(e.target.files?.[0] ?? null)}
            />
          </label>
        </form>
      </CardContent>
    </Card>
  );
}

function Failed({ p }: { p: Row }) {
  const retry = useRetryPayout();
  return (
    <li className="flex flex-wrap items-center gap-3 py-2">
      <span className="min-w-0 flex-1">
        {p.store_name} · {p.order_number}
        <span className="text-muted block text-xs">{p.seller_email}</span>
        {retry.error && <span className="text-danger block text-xs">{messageOf(retry.error)}</span>}
      </span>
      <span className="font-medium">{formatNaira(p.amount)}</span>
      <Button size="sm" loading={retry.isPending} onClick={() => retry.mutate(p.id)}>
        Retry
      </Button>
    </li>
  );
}

const PAGE = 50;
const KIND = { final: "Final", early: "First part", fee: "Fee" };

/** Every payout that was paid, by hand or through Paystack. */
function History() {
  const [limit, setLimit] = useState(PAGE);
  const { data, error } = usePayoutHistory(limit);
  const add = useAddReceipt();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <section aria-label="Payout history" className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">Payout history</h2>
        <p className="text-muted text-sm">
          {data.count} paid · {formatNaira(data.total_paid)} in total
        </p>
      </div>
      {add.error && <Alert tone="danger">{messageOf(add.error)}</Alert>}
      {data.items.length === 0 ? (
        <p className="text-muted text-sm">Nothing has been paid yet.</p>
      ) : (
        <ul className="divide-border divide-y text-sm">
          {data.items.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
              <span className="min-w-0 flex-1">
                {p.store_name} · {p.order_number} · {KIND[p.kind]}
                <span className="text-muted block text-xs">
                  {shortWhen(p.paid_at)}
                  {p.reference ? ` · ref ${p.reference}` : ""}
                </span>
              </span>
              <span className="font-medium">{formatNaira(p.amount)}</span>
              <Badge tone={p.method === "hand" ? "info" : "neutral"}>
                {p.method === "hand" ? "By hand" : "Paystack"}
              </Badge>
              {p.has_receipt && (
                <a
                  href={receiptUrl(p.id)}
                  target="_blank"
                  rel="noopener"
                  className="text-primary text-xs font-medium underline"
                >
                  Receipt
                </a>
              )}
              {p.method === "hand" && (
                <label className="text-muted hover:text-foreground cursor-pointer text-xs underline">
                  {p.has_receipt ? "Replace receipt" : "Add receipt"}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp,application/pdf"
                    aria-label={`Receipt for ${p.order_number}`}
                    className="sr-only"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (file) add.mutate({ id: p.id, file });
                      e.target.value = "";
                    }}
                  />
                </label>
              )}
            </li>
          ))}
        </ul>
      )}
      {data.items.length < data.count && (
        <Button variant="secondary" className="self-start" onClick={() => setLimit(limit + PAGE)}>
          Show more
        </Button>
      )}
    </section>
  );
}
