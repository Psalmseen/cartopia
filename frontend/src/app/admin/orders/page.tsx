"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";

import { ReasonDialog } from "@/components/orders/reason-dialog";
import { Alert } from "@/components/ui/alert";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { api, type Schemas } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { shortWhen } from "@/lib/time";

type Item = Schemas["AttentionItem"];
type Resolution = { item: Item; kind: "delivered" | "refund" | "return_refund" | "return_close" };

function dialogText({ item, kind }: Resolution) {
  const amount = formatNaira(item.amount);
  const text = {
    delivered: ["Mark as delivered?", "The seller's payout resumes.", "Mark delivered"],
    refund: ["Refund the buyer?", `${amount} goes back to the buyer.`, "Refund"],
    return_refund: ["Refund this return?", `${amount} goes back to the buyer.`, "Refund"],
    return_close: ["Close without a refund?", "The seller keeps the money.", "Close return"],
  }[kind];
  return {
    title: text[0],
    description: text[1],
    confirm: text[2],
    danger: kind !== "delivered",
  };
}

export default function AttentionPage() {
  const qc = useQueryClient();
  const [resolving, setResolving] = useState<Resolution | null>(null);
  const { data, error } = useQuery({
    queryKey: ["admin", "attention"],
    refetchInterval: 20_000,
    queryFn: () => unwrap(api.GET("/api/v1/admin/attention")),
  });
  const done = () => {
    setResolving(null);
    qc.invalidateQueries({ queryKey: ["admin", "attention"] });
  };
  const resolve = useMutation({
    mutationFn: ({ item, kind, reason }: Resolution & { reason: string }) => {
      if (kind === "return_refund" || kind === "return_close") {
        return unwrap(
          api.POST("/api/v1/admin/returns/{return_id}/resolve", {
            params: { path: { return_id: item.id } },
            body: { refund: kind === "return_refund", reason },
          }),
        );
      }
      const options = { params: { path: { seller_order_id: item.id } }, body: { reason } };
      return unwrap(
        kind === "refund"
          ? api.POST("/api/v1/admin/seller-orders/{seller_order_id}/refund", options)
          : api.POST("/api/v1/admin/seller-orders/{seller_order_id}/mark-delivered", options),
      );
    },
    onSuccess: done,
  });
  const retry = useMutation({
    mutationFn: (item: Item) =>
      unwrap(
        item.kind === "payout"
          ? api.POST("/api/v1/admin/payouts/{payout_id}/retry", {
              params: { path: { payout_id: item.id } },
            })
          : api.POST("/api/v1/admin/refunds/{refund_id}/retry", {
              params: { path: { refund_id: item.id } },
            }),
      ),
    onSuccess: done,
  });

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Orders needing attention</h1>
      {(error || retry.error) && <Alert tone="danger">{messageOf(error ?? retry.error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : !data.length ? (
        <p className="text-muted py-10 text-center text-sm">Nothing is stuck.</p>
      ) : (
        data.map((item) => (
          <Card key={`${item.kind}-${item.id}`}>
            <CardContent className="flex flex-wrap items-start gap-3">
              <div className="min-w-0 basis-full sm:grow sm:basis-0">
                <p className="font-medium">{item.title}</p>
                <p className="text-muted text-sm">
                  {formatNaira(item.amount)} · {shortWhen(item.created_at)}
                </p>
                <p className="mt-1 text-sm">{item.detail}</p>
              </div>
              {item.kind === "not_received" && (
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setResolving({ item, kind: "delivered" })}
                  >
                    It was delivered
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => setResolving({ item, kind: "refund" })}
                  >
                    Refund buyer
                  </Button>
                </div>
              )}
              {item.kind === "dispute" && (
                <Link
                  href={`/admin/disputes/${item.id}`}
                  className={buttonVariants({ size: "sm" })}
                >
                  Review and decide
                </Link>
              )}
              {item.kind === "return" && (
                <div className="flex flex-wrap gap-2">
                  <Link
                    href={`/admin/returns/${item.id}`}
                    className={buttonVariants({ size: "sm", variant: "ghost" })}
                  >
                    Details
                  </Link>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => setResolving({ item, kind: "return_close" })}
                  >
                    Close without refund
                  </Button>
                  <Button
                    size="sm"
                    variant="danger"
                    onClick={() => setResolving({ item, kind: "return_refund" })}
                  >
                    Refund buyer
                  </Button>
                </div>
              )}
              {(item.kind === "payout" || item.kind === "refund") && (
                <Button size="sm" loading={retry.isPending} onClick={() => retry.mutate(item)}>
                  Retry
                </Button>
              )}
            </CardContent>
          </Card>
        ))
      )}
      {resolving && (
        <ReasonDialog
          {...dialogText(resolving)}
          label="Why?"
          loading={resolve.isPending}
          error={resolve.error ? messageOf(resolve.error) : null}
          onClose={() => {
            setResolving(null);
            resolve.reset();
          }}
          onConfirm={(reason) => resolve.mutate({ ...resolving, reason })}
        />
      )}
    </div>
  );
}
