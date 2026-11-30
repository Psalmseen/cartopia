import { ShieldAlert } from "lucide-react";
import Link from "next/link";

import { Badge } from "@/components/ui/badge";
import { Card } from "@/components/ui/card";
import { DISPUTE_REASONS, DISPUTE_STATUS, type DisputeSummary } from "@/lib/disputes";
import { formatNaira } from "@/lib/money";
import { shortWhen } from "@/lib/time";

export function DisputeStatusBadge({ status }: { status: DisputeSummary["status"] }) {
  const [label, tone] = DISPUTE_STATUS[status];
  return <Badge tone={tone}>{label}</Badge>;
}

export function DisputeList({
  disputes,
  base,
  show,
  empty,
}: {
  disputes: DisputeSummary[];
  base: "/account/disputes" | "/seller/disputes" | "/admin/disputes";
  show: "store" | "buyer" | "both";
  empty: string;
}) {
  if (!disputes.length) {
    return (
      <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
        <ShieldAlert className="size-8" aria-hidden />
        {empty}
      </Card>
    );
  }
  return (
    <Card className="divide-border divide-y overflow-hidden">
      {disputes.map((d) => (
        <Link
          key={d.id}
          href={`${base}/${d.id}`}
          className="hover:bg-surface-muted flex items-center gap-3 p-4"
        >
          <div className="min-w-0 flex-1">
            <p className="font-medium">
              {d.reference}{" "}
              <span className="text-muted text-sm font-normal">
                ·{" "}
                {show === "store"
                  ? d.store_name
                  : show === "buyer"
                    ? d.buyer_name
                    : `${d.buyer_name} and ${d.store_name}`}
              </span>
            </p>
            <p className="line-clamp-1 text-sm">{DISPUTE_REASONS[d.reason]}</p>
            <div className="mt-1 flex flex-wrap items-center gap-2">
              <DisputeStatusBadge status={d.status} />
              <span className="text-muted text-xs">{shortWhen(d.created_at)}</span>
            </div>
          </div>
          <p className="font-semibold tabular-nums">{formatNaira(d.claim_amount)}</p>
        </Link>
      ))}
    </Card>
  );
}
