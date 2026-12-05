import { Suspense } from "react";

import { AddFromStore } from "@/components/cart/add-to-cart";
import { PageSpinner } from "@/components/ui/spinner";

export default function StoreAddToCartPage() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <AddFromStore />
    </Suspense>
  );
}
