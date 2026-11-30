"use client";

import { ArrowLeft, Minus, Plus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Select, Textarea } from "@/components/ui/input";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { RETURN_REASONS, useReturnOptions, useStartReturn, type ReturnReason } from "@/lib/returns";
import { dayOf } from "@/lib/time";

/** Start a return: choose items and a reason, check the amount, send. */
export function ReturnForm() {
  const parcel = useSearchParams().get("parcel") ?? "";
  const router = useRouter();
  const { data, error } = useReturnOptions(parcel);
  const start = useStartReturn();
  const [quantities, setQuantities] = useState<Record<string, number>>({});
  const [reason, setReason] = useState<ReturnReason | "">("");
  const [comment, setComment] = useState("");

  if (!parcel || error)
    return <Alert tone="danger">{error ? messageOf(error) : "Choose an order to return."}</Alert>;
  if (!data) return <PageSpinner />;
  const back = `/account/orders/${data.order_id}`;
  const chosen = data.items.filter((i) => quantities[i.order_item_id] > 0);
  const total = chosen.reduce((sum, i) => sum + i.unit_price * quantities[i.order_item_id], 0);
  const set = (id: string, value: number) => setQuantities((q) => ({ ...q, [id]: value }));

  return (
    <div className="flex flex-col gap-4">
      <Link href={back} className="text-muted inline-flex items-center gap-1 text-sm">
        <ArrowLeft className="size-4" aria-hidden /> Back to the order
      </Link>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Return items</h1>
        <p className="text-muted text-sm">
          {data.store_name} · {data.number}
          {!data.problem && data.return_by && ` · until ${dayOf(data.return_by)}`}
        </p>
      </div>
      {data.problem ? (
        <Alert tone="warning">{data.problem}</Alert>
      ) : (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!chosen.length || !reason) return;
            start.mutate(
              {
                seller_order_id: data.seller_order_id,
                items: chosen.map((i) => ({
                  order_item_id: i.order_item_id,
                  quantity: quantities[i.order_item_id],
                })),
                reason,
                comment: comment.trim() || null,
              },
              { onSuccess: (r) => router.replace(`/account/returns/${r.id}`) },
            );
          }}
        >
          {start.error && <Alert tone="danger">{messageOf(start.error)}</Alert>}
          <Alert tone="info" title="For items you're not satisfied with">
            You pay to send them back. If something arrived damaged, wrong or not as described,{" "}
            <Link
              href={`/account/disputes/new?parcel=${parcel}`}
              className="font-semibold underline"
            >
              report a problem instead
            </Link>{" "}
            so you aren&apos;t charged for the seller&apos;s mistake.
          </Alert>
          <Card className="divide-border divide-y">
            {data.items.map((item) => {
              const value = quantities[item.order_item_id] ?? 0;
              const max = item.returnable ? item.quantity : 0;
              return (
                <div key={item.order_item_id} className="flex items-center gap-3 p-4">
                  {item.thumb_url ? (
                    // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
                    <img src={item.thumb_url} alt="" className="size-14 rounded-md object-cover" />
                  ) : (
                    <span className="bg-surface-muted size-14 rounded-md" />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="line-clamp-2 text-sm font-medium">{item.title}</p>
                    <p className="text-muted text-xs">
                      {item.variant_label !== "Default" && `${item.variant_label} · `}
                      {formatNaira(item.unit_price)}
                      {!item.returnable
                        ? " · the seller doesn't accept returns"
                        : ` · ${item.quantity} can be returned`}
                    </p>
                  </div>
                  <div className="border-border flex items-center rounded-md border">
                    <button
                      type="button"
                      aria-label={`Return fewer ${item.title}`}
                      disabled={value <= 0}
                      onClick={() => set(item.order_item_id, value - 1)}
                      className="p-2 disabled:opacity-40"
                    >
                      <Minus className="size-3.5" />
                    </button>
                    <span
                      aria-label={`Returning ${item.title}`}
                      className="w-8 text-center text-sm tabular-nums"
                    >
                      {value}
                    </span>
                    <button
                      type="button"
                      aria-label={`Return more ${item.title}`}
                      disabled={value >= max}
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
          <Card>
            <CardContent className="flex flex-col gap-4">
              <Field label="Why are you returning it?">
                <Select value={reason} onChange={(e) => setReason(e.target.value as ReturnReason)}>
                  <option value="">Choose a reason</option>
                  {Object.entries(RETURN_REASONS)
                    .filter(([value]) => value !== "faulty") // that's a problem report
                    .map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                </Select>
              </Field>
              <Field label="Anything the seller should know" optional>
                <Textarea
                  maxLength={1000}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                />
              </Field>
              <p className="flex justify-between text-lg font-bold">
                <span>You&apos;ll be refunded</span>
                <span className="tabular-nums">{formatNaira(total)}</span>
              </p>
              <p className="text-muted text-xs">
                To your original payment method, after the seller receives and checks the items.
              </p>
              <Button
                type="submit"
                size="lg"
                disabled={!chosen.length || !reason}
                loading={start.isPending}
              >
                Request return
              </Button>
            </CardContent>
          </Card>
        </form>
      )}
    </div>
  );
}
