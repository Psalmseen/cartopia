"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import type { VerificationStatus } from "@/lib/seller";

export type AdminSellerDetail = Schemas["AdminSellerDetail"];

export function useAdminSellers(status: VerificationStatus) {
  return useQuery({
    queryKey: ["admin", "sellers", status],
    queryFn: () => unwrap(api.GET("/api/v1/admin/sellers", { params: { query: { status } } })),
  });
}

export function useAdminSeller(id: string) {
  return useQuery({
    queryKey: ["admin", "seller", id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/sellers/{seller_id}", { params: { path: { seller_id: id } } })),
  });
}

export function useReviewSeller(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: { approve: true } | { approve: false; reason: string }) =>
      unwrap(
        action.approve
          ? api.POST("/api/v1/admin/sellers/{seller_id}/verify", {
              params: { path: { seller_id: id } },
            })
          : api.POST("/api/v1/admin/sellers/{seller_id}/reject", {
              params: { path: { seller_id: id } },
              body: { reason: action.reason },
            }),
      ),
    onSuccess: (detail) => {
      qc.setQueryData(["admin", "seller", id], detail);
      qc.invalidateQueries({ queryKey: ["admin", "sellers"] });
    },
  });
}

/** The share of a pre-order paid to this seller up front when payouts are made by hand. */
export function useSetInitialPayout(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (percent: number | null) =>
      unwrap(
        api.PUT("/api/v1/admin/sellers/{seller_id}/initial-payout", {
          params: { path: { seller_id: id } },
          body: { percent },
        }),
      ),
    onSuccess: (detail) => qc.setQueryData(["admin", "seller", id], detail),
  });
}
