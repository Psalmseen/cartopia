"use client";

import {
  Baby,
  Car,
  Dumbbell,
  Laptop,
  Shirt,
  ShoppingBasket,
  Smartphone,
  Sofa,
  Sparkles,
  Tv,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";

import { useCategories } from "@/lib/catalog";

const ICONS: Record<string, LucideIcon> = {
  shirt: Shirt,
  smartphone: Smartphone,
  laptop: Laptop,
  tv: Tv,
  sofa: Sofa,
  sparkles: Sparkles,
  "shopping-basket": ShoppingBasket,
  baby: Baby,
  dumbbell: Dumbbell,
  car: Car,
};

export function DepartmentStrip() {
  const { data: departments } = useCategories();
  return (
    <nav
      aria-label="Departments"
      className="-mx-4 flex gap-3 overflow-x-auto px-4 pb-1 sm:grid sm:grid-cols-5 sm:overflow-visible lg:grid-cols-10"
    >
      {(departments ?? Array.from({ length: 10 }, () => null)).map((d, i) =>
        d ? (
          <Link
            key={d.slug}
            href={`/categories/${d.slug}`}
            className="hover:bg-surface flex w-20 shrink-0 flex-col items-center gap-2 rounded-lg p-2 text-center text-xs font-medium sm:w-auto"
          >
            <span className="bg-primary-soft text-primary flex size-12 items-center justify-center rounded-full">
              {(() => {
                const Icon = ICONS[d.icon ?? ""] ?? ShoppingBasket;
                return <Icon className="size-5" aria-hidden />;
              })()}
            </span>
            <span className="line-clamp-2">{d.name}</span>
          </Link>
        ) : (
          <div key={i} className="flex w-20 shrink-0 flex-col items-center gap-2 p-2 sm:w-auto">
            <span className="bg-surface-muted size-12 animate-pulse rounded-full" />
            <span className="bg-surface-muted h-3 w-12 animate-pulse rounded" />
          </div>
        ),
      )}
    </nav>
  );
}
