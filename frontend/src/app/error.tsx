"use client";

import { ErrorView } from "@/components/layout/error-view";

export default function Error(props: { error: unknown; retry: () => void }) {
  return (
    <main className="flex flex-1 flex-col justify-center">
      <ErrorView {...props} />
    </main>
  );
}
