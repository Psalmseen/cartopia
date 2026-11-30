import { Undo2 } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { formatNaira } from "@/lib/money";
import { RETURN_STATUS, type ReturnSummary } from "@/lib/returns";
import { shortWhen } from "@/lib/time";

export function ReturnStatusBadge({ status }: { status: ReturnSummary["status"] }) {
  const [label, tone] = RETURN_STATUS[status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function ReturnList({
  returns,
  base,
  showBuyer,
  empty,
}: {
  returns: ReturnSummary[];
  base: "/account/returns" | "/seller/returns";
  showBuyer?: boolean;
  empty: string;
}) {
  if (!returns.length) {
    return (
      <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
        <Undo2 className="size-8" aria-hidden />
        {empty}
      </Card>
    );
  }
  return (
    <Card className="divide-border divide-y overflow-hidden">
      {returns.map((r) => (
        <Link
          key={r.id}
          href={`${base}/${r.id}`}
          className="hover:bg-surface-muted flex items-center gap-3 p-4"
        >
          <div className="min-w-0 flex-1">
            <p className="font-medium">
              {r.reference}{" "}
              <span className="text-muted text-sm font-normal">
                · {showBuyer ? r.buyer_name : r.store_name}
              </span>
            </p>
            <p className="text-muted line-clamp-1 text-sm">
              {r.items.map((i) => `${i.quantity} × ${i.title}`).join(", ")}
            </p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <ReturnStatusBadge status={r.status} />
              <span className="text-muted text-xs">{shortWhen(r.created_at)}</span>
            </div>
          </div>
          <p className="font-semibold tabular-nums">{formatNaira(r.refund_amount)}</p>
        </Link>
      ))}
    </Card>
  );
}
