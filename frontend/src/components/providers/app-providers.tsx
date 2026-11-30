"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense, useState, type ReactNode } from "react";

import { Realtime } from "@/components/providers/realtime";
import { ReviewPrompts } from "@/components/reviews/review-prompts";
import { ApiError } from "@/lib/api/errors";

export function AppProviders({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: (count, error) =>
              !(error instanceof ApiError && error.status >= 400 && error.status < 500) &&
              count < 2,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      {children}
      <Realtime />
      <Suspense>
        <ReviewPrompts />
      </Suspense>
    </QueryClientProvider>
  );
}
