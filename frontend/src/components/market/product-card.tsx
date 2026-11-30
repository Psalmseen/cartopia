import { Clock, HandCoins, ImageOff, MapPin, Wallet } from "lucide-react";
import Link from "next/link";

import { Stars } from "@/components/reviews/stars";
import type { ProductCard as Card } from "@/lib/marketplace";
import { formatNaira } from "@/lib/money";
import { cn } from "@/lib/utils";

export function isUpdatedToday(iso: string | null | undefined) {
  return !!iso && Date.now() - new Date(iso).getTime() < 24 * 3600 * 1000;
}

export function ProductCard({
  product: p,
  className,
  showStore = true,
  priority = false,
}: {
  product: Card;
  className?: string;
  /** Hidden on a storefront, where every product is from the same store. */
  showStore?: boolean;
  /** For the cards visible as the page opens: their photos load first, not lazily. */
  priority?: boolean;
}) {
  const discount =
    p.compare_at_price && p.compare_at_price > p.price_min
      ? Math.round((1 - p.price_min / p.compare_at_price) * 100)
      : 0;
  return (
    <Link
      href={`/products/${p.slug}`}
      className={cn(
        "group border-border bg-surface shadow-card focus-visible:ring-ring flex flex-col overflow-hidden rounded-lg border transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:outline-none",
        className,
      )}
    >
      <div className="bg-surface-muted relative aspect-square">
        {p.thumb_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- API-served WebP thumbnail
          <img
            src={p.thumb_url}
            alt=""
            loading={priority ? "eager" : "lazy"}
            fetchPriority={priority ? "high" : "auto"}
            className="size-full object-cover transition-transform duration-300 group-hover:scale-[1.03]"
          />
        ) : (
          <ImageOff className="text-muted absolute inset-0 m-auto size-8" aria-hidden />
        )}
        <div className="absolute top-2 left-2 flex flex-col items-start gap-1">
          {discount >= 5 && (
            <span className="bg-danger text-danger-foreground rounded px-1.5 py-0.5 text-[11px] font-bold">
              -{discount}%
            </span>
          )}
          {p.fulfilment_type === "on_request" && (
            <span className="bg-info text-info-foreground inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-semibold">
              <Clock className="size-3" aria-hidden /> Pre-order
              {p.lead_time_days ? ` · ~${p.lead_time_days}d` : ""}
            </span>
          )}
        </div>
        {!p.in_stock && (
          <span className="absolute inset-x-0 bottom-0 bg-black/60 py-1 text-center text-xs font-medium text-white">
            Out of stock
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <h3 className="line-clamp-2 text-sm leading-snug font-medium">{p.title}</h3>
        <div className="mt-auto flex flex-wrap items-baseline gap-x-1.5">
          <span className="font-semibold tabular-nums">
            {formatNaira(p.price_min)}
            {p.price_max > p.price_min && <span className="text-muted text-xs font-normal">+</span>}
          </span>
          {discount >= 5 && (
            <span className="text-muted text-xs tabular-nums line-through">
              {formatNaira(p.compare_at_price)}
            </span>
          )}
        </div>
        {p.rating_count > 0 && (
          <p className="flex items-center gap-1 text-xs">
            <Stars rating={p.rating_avg ?? 0} className="[&_svg]:size-3" />
            <span className="text-muted">({p.rating_count})</span>
          </p>
        )}
        <div className="flex flex-wrap gap-1 text-[11px] font-medium">
          {p.is_negotiable && (
            <span className="bg-accent-soft text-accent-soft-foreground inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5">
              <HandCoins className="size-3" aria-hidden /> Negotiable
            </span>
          )}
          {p.allow_instalments && (
            <span className="bg-primary-soft text-primary-soft-foreground inline-flex items-center gap-0.5 rounded-full px-1.5 py-0.5">
              <Wallet className="size-3" aria-hidden /> Pay in 2
            </span>
          )}
          {p.condition !== "new" && (
            <span className="bg-surface-muted text-muted rounded-full px-1.5 py-0.5">
              {p.condition === "used" ? "Tokunbo" : "Refurbished"}
            </span>
          )}
        </div>
        {showStore && (
          <p className="text-muted flex items-center gap-1 truncate text-xs">
            <MapPin className="size-3 shrink-0" aria-hidden />
            <span className="truncate">
              {p.store_name} · {p.store_state}
            </span>
          </p>
        )}
      </div>
    </Link>
  );
}

export function ProductCardSkeleton() {
  return (
    <div className="border-border bg-surface overflow-hidden rounded-lg border">
      <div className="bg-surface-muted aspect-square animate-pulse" />
      <div className="flex flex-col gap-2 p-3">
        <div className="bg-surface-muted h-3.5 w-11/12 animate-pulse rounded" />
        <div className="bg-surface-muted h-3.5 w-2/3 animate-pulse rounded" />
        <div className="bg-surface-muted h-4 w-1/3 animate-pulse rounded" />
      </div>
    </div>
  );
}

export function ProductGrid({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4 lg:grid-cols-4">{children}</div>
  );
}
