import type { Metadata } from "next";
import { Suspense } from "react";

import { SearchView } from "@/components/market/search-view";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = { title: "Shop" };

export default function SearchPage() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <SearchView />
    </Suspense>
  );
}
