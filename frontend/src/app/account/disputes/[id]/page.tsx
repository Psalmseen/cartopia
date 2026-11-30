import { Suspense } from "react";

import { DisputeDetail } from "@/components/disputes/dispute-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/account/disputes/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <DisputeDetail params={params} side="buyer" />
    </Suspense>
  );
}
