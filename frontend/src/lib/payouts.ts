"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

export type PayoutSummary = Schemas["PayoutSummary"];

export function usePayouts() {
  return useQuery({
    queryKey: ["seller", "payouts"],
    refetchInterval: 30_000,
    queryFn: () => unwrap(api.GET("/api/v1/seller/payouts")),
  });
}

export function useBanks() {
  return useQuery({
    queryKey: ["seller", "banks"],
    staleTime: 60 * 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/seller/banks")),
  });
}

export function useAccountActions() {
  const qc = useQueryClient();
  const resolve = useMutation({
    mutationFn: (body: Schemas["AccountIn"]) =>
      unwrap(api.POST("/api/v1/seller/payout-account/resolve", { body })),
  });
  const save = useMutation({
    mutationFn: (body: Schemas["SaveAccountIn"]) =>
      unwrap(api.PUT("/api/v1/seller/payout-account", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller", "payouts"] }),
  });
  return { resolve, save };
}

export function useFeePreview(price: number | null | undefined, categoryId: string) {
  return useQuery({
    queryKey: ["seller", "fee", price, categoryId],
    enabled: !!price && price > 0 && !!categoryId,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/fee-preview", {
          params: { query: { price: price!, category_id: categoryId } },
        }),
      ),
  });
}
