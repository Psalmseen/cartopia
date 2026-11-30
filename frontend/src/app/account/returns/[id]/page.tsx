import { Suspense } from "react";

import { ReturnDetail } from "@/components/returns/return-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/account/returns/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <ReturnDetail params={params} side="buyer" />
    </Suspense>
  );
}
