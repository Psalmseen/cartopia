"use client";

import type { ReactNode } from "react";

import { ProductRail } from "@/components/market/product-rail";
import type { Rail } from "@/lib/recommendations";

/** The suggestion rows a page asked for, in the order the API ranked them. */
export function RecommendationRails({
  rails,
  showStore = true,
  hrefs = {},
  notes = {},
}: {
  rails: Rail[] | undefined;
  showStore?: boolean;
  /** "See all" links, by rail key. */
  hrefs?: Record<string, string>;
  /** Replaces a rail's subtitle, by rail key. */
  notes?: Record<string, ReactNode>;
}) {
  return rails?.map((rail) => (
    <ProductRail
      key={rail.key}
      title={rail.title}
      subtitle={notes[rail.key] ?? rail.subtitle ?? undefined}
      products={rail.items}
      href={hrefs[rail.key]}
      showStore={showStore}
    />
  ));
}
