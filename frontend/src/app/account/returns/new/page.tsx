import type { Metadata } from "next";
import { Suspense } from "react";

import { ReturnForm } from "@/components/returns/return-form";
import { PageSpinner } from "@/components/ui/spinner";

export const metadata: Metadata = { title: "Return items" };

export default function Page() {
  return (
    <Suspense fallback={<PageSpinner />}>
      <ReturnForm />
    </Suspense>
  );
}
