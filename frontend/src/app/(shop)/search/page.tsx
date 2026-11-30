import type { Metadata } from "next";
import { Suspense } from "react";

import { SearchView } from "@/components/market/search-view";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = {
  title: "Shop",
  description: "Search products from verified Nigerian sellers on Cartopia.",
  alternates: { canonical: "/search" },
};

export default function SearchPage() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <SearchView />
    </Suspense>
  );
}
