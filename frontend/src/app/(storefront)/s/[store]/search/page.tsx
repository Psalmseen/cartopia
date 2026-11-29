import type { Metadata } from "next";
import { Suspense } from "react";

import { SearchView } from "@/components/market/search-view";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = { title: "Shop", alternates: { canonical: "/search" } };

export default function StoreSearchPage({ params }: PageProps<"/s/[store]/search">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <Content params={params} />
    </Suspense>
  );
}

async function Content({ params }: { params: Promise<{ store: string }> }) {
  const { store } = await params;
  return (
    <Suspense fallback={<PageSpinner />}>
      <SearchView fixedStore={store} />
    </Suspense>
  );
}
