import { Check } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { STATUS_LABEL, type FulfilmentStatus, type SellerOrder } from "@/lib/orders";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

const TONE: Record<FulfilmentStatus, "neutral" | "info" | "warning" | "success" | "danger"> = {
  pending_payment: "warning",
  paid: "info",
  processing: "info",
  shipped: "warning",
  delivered: "success",
  completed: "success",
  cancelled: "danger",
};

export function OrderStatusBadge({ status }: { status: FulfilmentStatus }) {
  return <Badge tone={TONE[status]}>{STATUS_LABEL[status]}</Badge>;
}

/** Paid → prepared → shipped → delivered → completed. */
export function Timeline({ order, paidAt }: { order: SellerOrder; paidAt?: string | null }) {
  if (order.status === "cancelled" || order.status === "pending_payment") return null;
  const reached = ["paid", "processing", "shipped", "delivered", "completed"].indexOf(order.status);
  const steps = [
    { label: "Paid", at: paidAt },
    { label: "Prepared", at: null },
    { label: "Shipped", at: order.shipped_at },
    { label: "Delivered", at: order.delivered_at },
    { label: "Completed", at: order.completed_at },
  ];
  return (
    <ol aria-label="Order progress" className="flex">
      {steps.map((step, i) => {
        const done = i <= reached;
        return (
          <li
            key={step.label}
            aria-current={i === reached ? "step" : undefined}
            className="relative flex flex-1 flex-col items-center gap-1 text-center"
          >
            {i > 0 && (
              <span
                aria-hidden
                className={cn(
                  "absolute top-3 right-1/2 h-0.5 w-full",
                  done ? "bg-primary" : "bg-border",
                )}
              />
            )}
            <span
              className={cn(
                "relative z-10 flex size-6 items-center justify-center rounded-full",
                done ? "bg-primary text-primary-foreground" : "bg-surface-muted",
              )}
            >
              {done && <Check className="size-3.5" aria-hidden />}
            </span>
            <span className={cn("text-[11px] leading-tight", !done && "text-muted")}>
              {step.label}
              {done && step.at && <span className="text-muted block">{shortWhen(step.at)}</span>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}
