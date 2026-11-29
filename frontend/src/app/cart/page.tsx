import { Suspense } from "react";

import { CartPage } from "@/components/cart/cart-view";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <CartPage />
    </Suspense>
  );
}
