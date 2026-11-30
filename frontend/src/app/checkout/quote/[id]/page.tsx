import { Suspense } from "react";

import { QuoteCheckout } from "@/components/checkout/quote-checkout";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/checkout/quote/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <QuoteCheckout params={params} />
    </Suspense>
  );
}
