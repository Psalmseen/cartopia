import Link from "next/link";
import type { ReactNode } from "react";

import type { SellerOrder } from "@/lib/orders";
import { formatNaira } from "@/lib/money";

export function OrderItemList({
  items,
  action,
}: {
  items: SellerOrder["items"];
  /** Something to offer under an item, e.g. "Write a review". */
  action?: (item: SellerOrder["items"][number]) => ReactNode;
}) {
  return (
    <ul className="divide-border divide-y">
      {items.map((item) => (
        <li key={item.id} className="flex gap-3 py-3">
          {item.thumb_url ? (
            // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
            <img src={item.thumb_url} alt="" className="size-14 rounded-md object-cover" />
          ) : (
            <span className="bg-surface-muted size-14 rounded-md" />
          )}
          <div className="min-w-0 flex-1">
            <Link
              href={`/products/${item.product_slug}`}
              className="line-clamp-2 text-sm font-medium hover:underline"
            >
              {item.title}
            </Link>
            <p className="text-muted text-xs">
              {item.variant_label !== "Default" && `${item.variant_label} · `}
              {item.quantity} × {formatNaira(item.unit_price)}
            </p>
            {action?.(item)}
          </div>
          <p className="text-sm font-medium tabular-nums">{formatNaira(item.line_total)}</p>
        </li>
      ))}
    </ul>
  );
}
