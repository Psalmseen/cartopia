"use client";

import Link from "next/link";

import { PayoutAccountCard } from "@/components/seller/orders/payout-account";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { formatNaira } from "@/lib/money";
import { usePayouts } from "@/lib/payouts";
import { cn } from "@/lib/utils";

const STATUS: Record<string, [string, "neutral" | "info" | "warning" | "success" | "danger"]> = {
  held: ["Held", "neutral"],
  refunded: ["Refunded", "danger"],
  awaiting_account: ["Needs bank account", "warning"],
  awaiting_manual: ["Being paid", "info"],
  pending: ["Queued", "info"],
  processing: ["Sending", "info"],
  success: ["Paid", "success"],
  failed: ["Failed", "danger"],
  cancelled: ["Cancelled", "neutral"],
};

export default function PayoutsPage() {
  const { data, error } = usePayouts();
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Payouts</h1>
      <dl className="grid gap-3 sm:grid-cols-3">
        {(
          [
            ["Held until orders complete", data.held],
            ["On the way", data.on_the_way],
            ["Paid to you", data.paid],
          ] as const
        ).map(([label, value]) => (
          <Card key={label} className="p-4">
            <dt className="text-muted text-sm">{label}</dt>
            <dd className="text-2xl font-semibold tabular-nums">{formatNaira(value)}</dd>
          </Card>
        ))}
      </dl>
      {data.owed > 0 && (
        <Alert tone="warning" title={`You owe ${formatNaira(data.owed)}`}>
          Money released to you for an order that was later refunded. It will be taken from your
          next payouts.
        </Alert>
      )}
      <PayoutAccountCard account={data.account} />
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-surface-muted text-muted text-left text-xs">
            <tr>
              {["Order", "Items", "Fee", "You receive", "Status"].map((h) => (
                <th
                  key={h}
                  className={cn(
                    "px-3 py-2 font-medium sm:px-4",
                    (h === "Items" || h === "Fee") && "hidden sm:table-cell",
                  )}
                >
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-border divide-y">
            {data.rows.map((r) => (
              <tr key={r.seller_order_id}>
                <td className="px-3 py-3 sm:px-4">
                  <Link href={`/seller/orders/${r.seller_order_id}`} className="text-primary">
                    {r.number}
                  </Link>
                </td>
                <td className="hidden px-4 py-3 tabular-nums sm:table-cell">
                  {formatNaira(r.gross)}
                </td>
                <td className="text-muted hidden px-4 py-3 tabular-nums sm:table-cell">
                  {formatNaira(r.commission)}
                </td>
                <td className="px-3 py-3 font-medium tabular-nums sm:px-4">
                  {formatNaira(r.net)}
                  {r.early > 0 && (
                    <span className="text-muted block text-xs font-normal">
                      {formatNaira(r.early)} released early
                    </span>
                  )}
                </td>
                <td className="px-3 py-3 sm:px-4">
                  <Badge tone={STATUS[r.status]?.[1]}>{STATUS[r.status]?.[0] ?? r.status}</Badge>
                </td>
              </tr>
            ))}
            {!data.rows.length && (
              <tr>
                <td colSpan={5} className="text-muted px-4 py-8 text-center">
                  No sales yet.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </Card>
    </div>
  );
}
