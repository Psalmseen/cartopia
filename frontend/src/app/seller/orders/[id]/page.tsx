import { Suspense } from "react";

import { SaleDetail } from "@/components/seller/orders/sale-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/seller/orders/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <SaleDetail params={params} />
    </Suspense>
  );
}
