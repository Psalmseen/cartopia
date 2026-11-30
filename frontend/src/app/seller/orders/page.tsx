"use client";

import { Receipt } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { OrderStatusBadge } from "@/components/orders/status";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { useSales, type FulfilmentStatus } from "@/lib/orders";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

const TABS: [FulfilmentStatus | null, string][] = [
  [null, "All"],
  ["paid", "New"],
  ["sourcing", "To buy"],
  ["sourced", "Bought"],
  ["processing", "Preparing"],
  ["shipped", "Shipped"],
  ["delivered", "Delivered"],
  ["completed", "Completed"],
  ["cancelled", "Cancelled"],
];

export default function SellerOrdersPage() {
  const [state, setState] = useState<FulfilmentStatus | null>(null);
  const { data, error } = useSales(state);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Orders</h1>
      <div role="tablist" className="flex gap-1 overflow-x-auto">
        {TABS.map(([value, label]) => (
          <button
            key={label}
            role="tab"
            aria-selected={state === value}
            onClick={() => setState(value)}
            className={cn(
              "rounded-full px-3 py-1.5 text-sm font-medium whitespace-nowrap",
              state === value
                ? "bg-primary text-primary-foreground"
                : "text-muted hover:bg-surface-muted",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : !data.length ? (
        <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
          <Receipt className="size-8" aria-hidden />
          {state ? "No orders here." : "Paid orders appear here."}
        </Card>
      ) : (
        <Card className="divide-border divide-y overflow-hidden">
          {data.map((o) => (
            <Link
              key={o.id}
              href={`/seller/orders/${o.id}`}
              className="hover:bg-surface-muted flex items-center gap-3 p-4"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {o.number}{" "}
                  <span className="text-muted text-sm font-normal">· {o.buyer_name}</span>
                </p>
                <p className="text-muted line-clamp-1 text-sm">
                  {o.items.map((i) => `${i.quantity} × ${i.title}`).join(", ")}
                </p>
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <OrderStatusBadge status={o.status} />
                  {o.not_received_at && <Badge tone="danger">Not received</Badge>}
                  <span className="text-muted text-xs">{shortWhen(o.created_at)}</span>
                </div>
              </div>
              <p className="font-semibold tabular-nums">{formatNaira(o.subtotal)}</p>
            </Link>
          ))}
        </Card>
      )}
    </div>
  );
}
