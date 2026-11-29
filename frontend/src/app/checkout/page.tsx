import { Suspense } from "react";

import { CheckoutPage } from "@/components/checkout/checkout-view";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <CheckoutPage />
    </Suspense>
  );
}
