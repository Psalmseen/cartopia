"use client";

import { Package } from "lucide-react";
import Link from "next/link";

import { OrderStatusBadge } from "@/components/orders/status";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { useOrders } from "@/lib/orders";
import { dayLabel } from "@/lib/time";

export function OrderList() {
  const { data, error } = useOrders();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">My orders</h1>
      {!data.length && (
        <Card className="flex flex-col items-center gap-3 px-6 py-12 text-center">
          <Package className="text-muted size-9" aria-hidden />
          <p className="text-muted text-sm">You haven&apos;t ordered anything yet.</p>
          <Link href="/search" className={buttonVariants()}>
            Start shopping
          </Link>
        </Card>
      )}
      {data.map((o) => (
        <Link key={o.id} href={`/account/orders/${o.id}`}>
          <Card className="hover:bg-surface-muted flex flex-col gap-2 p-4">
            <div className="flex items-center justify-between gap-3">
              <span className="font-semibold">{o.reference}</span>
              <span className="font-semibold tabular-nums">{formatNaira(o.total)}</span>
            </div>
            <p className="text-muted line-clamp-1 text-sm">
              {dayLabel(o.created_at)} ·{" "}
              {o.seller_orders.flatMap((s) => s.items.map((i) => i.title)).join(", ")}
            </p>
            <div className="flex flex-wrap gap-2">
              {o.status === "pending_payment" ? (
                <Badge tone="warning">Awaiting payment</Badge>
              ) : (
                o.seller_orders.map((s) => (
                  <span key={s.id} className="flex items-center gap-1 text-xs">
                    {o.seller_orders.length > 1 && s.store.name}
                    <OrderStatusBadge status={s.status} />
                  </span>
                ))
              )}
            </div>
          </Card>
        </Link>
      ))}
    </div>
  );
}
