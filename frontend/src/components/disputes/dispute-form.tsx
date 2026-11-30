"use client";

import { ArrowLeft, Minus, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { FilePicker } from "@/components/disputes/file-picker";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Select, Textarea } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import {
  DISPUTE_REASONS,
  useDisputeOptions,
  useOpenDispute,
  type DisputeReason,
} from "@/lib/disputes";
import { formatNaira } from "@/lib/money";
import { dayOf } from "@/lib/time";

/** Report something damaged, wrong, incomplete, misdescribed or missing, with evidence. */
export function DisputeForm() {
  const parcel = useSearchParams().get("parcel") ?? "";
  const router = useRouter();
  const { data, error } = useDisputeOptions(parcel);
  const open = useOpenDispute();
  const [reason, setReason] = useState<DisputeReason | "">("");
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const [description, setDescription] = useState("");
  const [files, setFiles] = useState<File[]>([]);

  if (!parcel || error)
    return <Alert tone="danger">{error ? messageOf(error) : "Choose an order."}</Alert>;
  if (!data) return <PageSpinner />;
  const back = `/account/orders/${data.order_id}`;
  const reasons = (Object.keys(DISPUTE_REASONS) as DisputeReason[]).filter((r) =>
    r === "not_delivered" ? data.can_report_missing : !data.problem,
  );
  const missing = reason === "not_delivered" || (data.can_report_missing && reasons.length === 1);
  const picked = missing ? "not_delivered" : reason;
  const chosen = data.items.filter((i) => quantities[i.order_item_id] > 0);
  const ready =
    !!picked &&
    description.trim().length >= 10 &&
    (missing || (chosen.length > 0 && files.length > 0));
  const set = (id: string, value: number) => setQuantities((q) => ({ ...q, [id]: value }));

  return (
    <div className="flex flex-col gap-4">
      <Link href={back} className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> Back to the order
      </Link>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Report a problem</h1>
        <p className="text-muted text-sm">
          {data.store_name} · {data.number}
          {!data.problem && data.report_by && ` · until ${dayOf(data.report_by)}`}
        </p>
      </div>
      {!reasons.length ? (
        <Alert tone="warning">{data.problem}</Alert>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!ready) return;
            open.mutate(
              {
                data: {
                  seller_order_id: data.seller_order_id,
                  reason: picked,
                  description: description.trim(),
                  items: missing
                    ? []
                    : chosen.map((i) => ({
                        order_item_id: i.order_item_id,
                        quantity: quantities[i.order_item_id],
                      })),
                },
                files: missing ? [] : files,
              },
              { onSuccess: (d) => router.replace(`/account/disputes/${d.id}`) },
            );
          }}
        >
          {open.error && <Alert tone="danger">{messageOf(open.error)}</Alert>}
          <Card>
            <CardContent>
              <Field label="What's wrong?">
                <Select value={picked} onChange={(e) => setReason(e.target.value as DisputeReason)}>
                  {!missing && <option value="">Choose</option>}
                  {reasons.map((r) => (
                    <option key={r} value={r}>
                      {DISPUTE_REASONS[r]}
                    </option>
                  ))}
                </Select>
              </Field>
            </CardContent>
          </Card>
          {!missing && picked && (
            <Card className="divide-border divide-y">
              <h2 className="p-4 font-semibold">Which items?</h2>
              {data.items.map((item) => {
                const value = quantities[item.order_item_id] ?? 0;
                return (
                  <div key={item.order_item_id} className="flex items-center gap-3 p-4">
                    {item.thumb_url ? (
                      // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
                      <img
                        src={item.thumb_url}
                        alt=""
                        className="size-14 rounded-md object-cover"
                      />
                    ) : (
                      <span className="bg-surface-muted size-14 rounded-md" />
                    )}
                    <div className="min-w-0 flex-1">
                      <p className="line-clamp-2 text-sm font-medium">{item.title}</p>
                      <p className="text-muted text-xs">
                        {item.variant_label !== "Default" && `${item.variant_label} · `}
                        {formatNaira(item.unit_price)}
                      </p>
                    </div>
                    <div className="border-border flex items-center rounded-md border">
                      <button
                        type="button"
                        aria-label={`Report fewer ${item.title}`}
                        disabled={value <= 0}
                        onClick={() => set(item.order_item_id, value - 1)}
                        className="p-2 disabled:opacity-40"
                      >
                        <Minus className="size-3.5" />
                      </button>
                      <span
                        aria-label={`Reporting ${item.title}`}
                        className="w-8 text-center text-sm tabular-nums"
                      >
                        {value}
                      </span>
                      <button
                        type="button"
                        aria-label={`Report more ${item.title}`}
                        disabled={value >= item.quantity}
                        onClick={() => set(item.order_item_id, value + 1)}
                        className="p-2 disabled:opacity-40"
                      >
                        <Plus className="size-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </Card>
          )}
          {picked && (
            <Card>
              <CardContent className="flex flex-col gap-4">
                <Field label="Describe what happened" hint="At least 10 characters">
                  <Textarea
                    maxLength={2000}
                    value={description}
                    onChange={(e) => setDescription(e.target.value)}
                  />
                </Field>
                {!missing && (
                  <div>
                    <p className="text-sm font-medium">Show the problem</p>
                    <p className="text-muted mb-2 text-xs">
                      At least one photo (up to {data.max_photo_mb} MB) or video (up to{" "}
                      {data.max_video_mb} MB). Only you, the seller and Cartopia see them.
                    </p>
                    <FilePicker files={files} onChange={setFiles} max={data.max_files} />
                  </div>
                )}
                <p className="text-muted text-xs">
                  The seller&apos;s payment is held while this is open. They have a few days to
                  answer, then Cartopia can decide.
                </p>
                <Button type="submit" size="lg" disabled={!ready} loading={open.isPending}>
                  Send report
                </Button>
              </CardContent>
            </Card>
          )}
        </form>
      )}
    </div>
  );
}
