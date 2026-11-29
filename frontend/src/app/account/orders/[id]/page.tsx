import { Suspense } from "react";

import { OrderDetail } from "@/components/orders/order-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/account/orders/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <OrderDetail params={params} />
    </Suspense>
  );
}
