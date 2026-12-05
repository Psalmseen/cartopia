"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, apiUrl, refreshSession } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

const key = ["admin", "manual-payouts"];

/** Payouts waiting for an admin to pay them by hand, or stuck. */
export function useManualPayouts() {
  return useQuery({
    queryKey: key,
    refetchInterval: 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/admin/manual-payouts")),
  });
}

const historyKey = ["admin", "payout-history"];

export const receiptUrl = (id: string) => apiUrl(`/api/v1/admin/payouts/${id}/receipt`);

async function sendReceipt(id: string, file: File): Promise<void> {
  const form = new FormData();
  form.append("file", file);
  const send = () => fetch(receiptUrl(id), { method: "POST", body: form, credentials: "include" });
  let res: Response;
  try {
    res = await send();
    if (res.status === 401 && (await refreshSession())) res = await send();
  } catch {
    throw new ApiError(0, { detail: "Upload failed. Check your connection and try again." });
  }
  if (!res.ok) throw new ApiError(res.status, await res.json().catch(() => undefined));
}

/** Marks a payout paid. A receipt is sent first, so a failed upload leaves it unpaid. */
export function useMarkPaid() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (v: { id: string; reference: string; receipt: File | null }) => {
      if (v.receipt) await sendReceipt(v.id, v.receipt);
      return unwrap(
        api.POST("/api/v1/admin/payouts/{payout_id}/mark-paid", {
          params: { path: { payout_id: v.id } },
          body: { reference: v.reference.trim() || null },
        }),
      );
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: key });
      qc.invalidateQueries({ queryKey: historyKey });
      qc.invalidateQueries({ queryKey: ["admin", "attention"] });
    },
  });
}

/** Adds or replaces the receipt of a payout that was paid by hand. */
export function useAddReceipt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: string; file: File }) => sendReceipt(v.id, v.file),
    onSuccess: () => qc.invalidateQueries({ queryKey: historyKey }),
  });
}

/** Every payout that was paid, newest first; `limit` grows to load more. */
export function usePayoutHistory(limit: number) {
  return useQuery({
    queryKey: [...historyKey, limit],
    queryFn: () =>
      unwrap(api.GET("/api/v1/admin/payouts/history", { params: { query: { limit } } })),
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
