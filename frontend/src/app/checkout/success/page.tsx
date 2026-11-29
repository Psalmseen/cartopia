import { Suspense } from "react";

import { PaymentResult } from "@/components/checkout/payment-result";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <PaymentResult />
    </Suspense>
  );
}
