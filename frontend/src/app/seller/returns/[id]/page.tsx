import { Suspense } from "react";

import { ReturnDetail } from "@/components/returns/return-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/seller/returns/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <ReturnDetail params={params} side="seller" />
    </Suspense>
  );
}
