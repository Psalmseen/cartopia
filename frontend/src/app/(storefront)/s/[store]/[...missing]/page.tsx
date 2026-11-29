import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";

export const metadata: Metadata = { title: "Page not found" };

/** Unknown paths on a store's site show the store's own "not found", not the marketplace's. */
export default function MissingStorePage() {
  return (
    <Suspense>
      <Missing />
    </Suspense>
  );
}

async function Missing(): Promise<never> {
  notFound();
}
