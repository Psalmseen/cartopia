import { Suspense } from "react";

import { CategoryView } from "@/components/market/category-view";
import { PageSpinner } from "@/components/ui/spinner";

export default function CategoryPage({ params }: PageProps<"/categories/[slug]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <CategoryView params={params} />
    </Suspense>
  );
}
