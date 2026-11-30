import { Suspense } from "react";

import { ReturnDetail } from "@/components/returns/return-detail";
import { PageSpinner } from "@/components/ui/spinner";

export default function Page({ params }: PageProps<"/admin/returns/[id]">) {
  return (
    <Suspense fallback={<PageSpinner />}>
      <ReturnDetail params={params} side="admin" />
    </Suspense>
  );
}
