"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { ProductCard, ProductCardSkeleton } from "@/components/market/product-card";
import type { ProductCard as Card } from "@/lib/marketplace";

/** Horizontally scrolling row of products (home page, "similar items", recently viewed). */
export function ProductRail({
  title,
  subtitle,
  href,
  products,
  loading,
  showStore,
  priority,
}: {
  title: string;
  subtitle?: ReactNode;
  href?: string;
  products: Card[] | undefined;
  loading?: boolean;
  showStore?: boolean;
  /** The first row a new visitor sees: load its first photos ahead of the rest. */
  priority?: boolean;
}) {
  if (!loading && !products?.length) return null;
  return (
    <section className="flex flex-col gap-3" aria-label={title}>
      <div className="flex items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{title}</h2>
          {subtitle && <p className="text-muted text-sm">{subtitle}</p>}
        </div>
        {href && (
          <Link
            href={href}
            className="text-primary inline-flex items-center gap-1 text-sm font-medium hover:underline"
          >
            See all <ArrowRight className="size-4" aria-hidden />
          </Link>
        )}
      </div>
      <div className="-mx-4 flex snap-x [scrollbar-width:thin] gap-3 overflow-x-auto px-4 pb-2">
        {loading
          ? Array.from({ length: 5 }).map((_, i) => (
              <div key={i} className="w-40 shrink-0 sm:w-48">
                <ProductCardSkeleton />
              </div>
            ))
          : products!.map((p, i) => (
              <div key={p.id} className="w-40 shrink-0 snap-start sm:w-48">
                <ProductCard
                  product={p}
                  className="h-full"
                  showStore={showStore}
                  priority={priority && i < 2}
                />
              </div>
            ))}
      </div>
    </section>
  );
}
