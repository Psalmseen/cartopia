"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

const key = ["admin", "manual-payouts"];

/** Payouts waiting for an admin to pay them from their own bank, then the last few done. */
export function useManualPayouts() {
  return useQuery({
    queryKey: key,
    refetchInterval: 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/admin/manual-payouts")),
  });
}

export function useMarkPaid() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; reference: string }) =>
      unwrap(
        api.POST("/api/v1/admin/payouts/{payout_id}/mark-paid", {
          params: { path: { payout_id: v.id } },
          body: { reference: v.reference.trim() || null },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: ["admin", "attention"] });
    },
  });
}

/** An old Paystack attempt failed: try again, which in manual mode moves it to the by-hand list. */
export function useRetryPayout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST("/api/v1/admin/payouts/{payout_id}/retry", {
          params: { path: { payout_id: id } },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: ["admin", "attention"] });
    },
  });
}
