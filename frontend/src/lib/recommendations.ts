"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";
import { discardQueue, flush, sessionId } from "@/lib/track";

export type Rail = Schemas["Rail"];
export type RecommendationContext = "home" | "product" | "cart";

/** Product suggestions for one page (plan §5.2). */
export function useRecommendations(
  context: RecommendationContext,
  { products, store }: { products?: string[]; store?: string } = {},
) {
  const { data: me, isPending } = useMe();
  return useQuery({
    queryKey: ["market", "recommendations", context, products, store, me?.id ?? null],
    // Wait to know who's asking, so a signed-in shopper doesn't first see a stranger's rails.
    enabled: !isPending && (context === "home" || !!products?.length),
    staleTime: 0,
    queryFn: async () => {
      await flush(); // what they just looked at should count
      return unwrap(
        api.GET("/api/v1/recommendations", {
          params: {
            query: { context, product: products, store },
            header: { "x-session-id": sessionId() },
          },
        }),
      );
    },
  });
}

const personalizationKey = ["me", "personalization"] as const;

export function usePersonalization() {
  return useQuery({
    queryKey: personalizationKey,
    queryFn: () => unwrap(api.GET("/api/v1/me/personalization")),
  });
}

export function useSetPersonalization() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (enabled: boolean) => {
      if (!enabled) discardQueue();
      return unwrap(api.PATCH("/api/v1/me/personalization", { body: { enabled } }));
    },
    onSuccess: (data) => {
      qc.setQueryData(personalizationKey, data);
      qc.removeQueries({ queryKey: ["market"] });
    },
  });
}

export function useClearHistory() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => {
      discardQueue();
      return unwrap(
        api.DELETE("/api/v1/me/personalization/history", {
          params: { query: { session_id: sessionId() } },
        }),
      );
    },
    onSuccess: () => {
      qc.removeQueries({ queryKey: ["market"] });
      return qc.invalidateQueries({ queryKey: personalizationKey });
    },
  });
}
