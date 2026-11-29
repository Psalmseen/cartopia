import { Clock, HandCoins } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { STATUS_LABEL, type ProductStatus } from "@/lib/catalog";

export function StatusBadge({ status }: { status: ProductStatus }) {
  const tone = status === "active" ? "success" : status === "draft" ? "neutral" : "warning";
  return <Badge tone={tone}>{STATUS_LABEL[status]}</Badge>;
}

export function TypeBadges({
  fulfilment,
  negotiable,
  leadTime,
}: {
  fulfilment: "in_stock" | "on_request";
  negotiable: boolean;
  leadTime?: number | null;
}) {
  return (
    <>
      {fulfilment === "on_request" && (
        <Badge tone="info">
          <Clock aria-hidden /> Pre-order{leadTime ? ` · ~${leadTime}d` : ""}
        </Badge>
      )}
      {negotiable && (
        <Badge tone="accent">
          <HandCoins aria-hidden /> Negotiable
        </Badge>
      )}
    </>
  );
}
