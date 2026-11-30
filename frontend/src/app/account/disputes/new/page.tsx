import type { Metadata } from "next";
import { Suspense } from "react";

import { DisputeForm } from "@/components/disputes/dispute-form";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = { title: "Report a problem" };

export default function Page() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <DisputeForm />
    </Suspense>
  );
}
