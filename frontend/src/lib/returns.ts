"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

export type Return = Schemas["ReturnOut"];
export type ReturnSummary = Schemas["ReturnSummary"];
export type ReturnStatus = Schemas["ReturnStatus"];
export type ReturnReason = Schemas["ReturnReason"];

export const RETURN_STATUS: Record<
  ReturnStatus,
  [string, "neutral" | "info" | "warning" | "success" | "danger"]
> = {
  requested: ["Requested", "warning"],
  approved: ["Approved: send it back", "info"],
  in_transit: ["On its way back", "info"],
  received: ["Being checked", "info"],
  inspection_failed: ["Not accepted", "danger"],
  escalated: ["Cartopia is reviewing", "warning"],
  refunded: ["Refunded", "success"],
  rejected: ["Declined", "danger"],
  cancelled: ["Cancelled", "neutral"],
  closed: ["Closed without refund", "neutral"],
};

export const RETURN_REASONS: Record<ReturnReason, string> = {
  wrong_size: "Wrong size or fit",
  changed_mind: "I changed my mind",
  not_needed: "I no longer need it",
  other: "Something else",
  faulty: "Faulty or wrong item",
};

export function useReturnOptions(sellerOrderId: string) {
  return useQuery({
    queryKey: ["returns", "options", sellerOrderId],
    enabled: !!sellerOrderId,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/me/seller-orders/{seller_order_id}/return-options", {
          params: { path: { seller_order_id: sellerOrderId } },
        }),
      ),
  });
}

export function useStartReturn() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["ReturnIn"]) => unwrap(api.POST("/api/v1/returns", { body })),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["returns"] });
      qc.invalidateQueries({ queryKey: ["orders"] });
    },
  });
}

export function useReturns(side: "buyer" | "seller", openOnly = false) {
  return useQuery({
    queryKey: ["returns", side, openOnly],
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(
        side === "buyer"
          ? api.GET("/api/v1/me/returns")
          : api.GET("/api/v1/seller/returns", { params: { query: { open: openOnly } } }),
      ),
  });
}

export function useReturn(id: string) {
  return useQuery({
    queryKey: ["returns", "detail", id],
    refetchInterval: 20_000,
    queryFn: () =>
      unwrap(api.GET("/api/v1/returns/{return_id}", { params: { path: { return_id: id } } })),
  });
}

export type ReturnAction =
  | { type: "cancel" | "receive" }
  | { type: "sent"; body: Schemas["SentIn"] }
  | { type: "approve"; body: Schemas["ApproveIn"] }
  | { type: "appeal" | "reject"; note: string }
  | { type: "inspect"; body: Schemas["InspectIn"] };

export function useReturnAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: ReturnAction) => {
      const params = { path: { return_id: id } };
      switch (action.type) {
        case "cancel":
          return unwrap(api.POST("/api/v1/me/returns/{return_id}/cancel", { params }));
        case "sent":
          return unwrap(
            api.POST("/api/v1/me/returns/{return_id}/sent", { params, body: action.body }),
          );
        case "appeal":
          return unwrap(
            api.POST("/api/v1/me/returns/{return_id}/appeal", {
              params,
              body: { note: action.note },
            }),
          );
        case "approve":
          return unwrap(
            api.POST("/api/v1/seller/returns/{return_id}/approve", { params, body: action.body }),
          );
        case "reject":
          return unwrap(
            api.POST("/api/v1/seller/returns/{return_id}/reject", {
              params,
              body: { note: action.note },
            }),
          );
        case "receive":
          return unwrap(api.POST("/api/v1/seller/returns/{return_id}/receive", { params }));
        case "inspect":
          return unwrap(
            api.POST("/api/v1/seller/returns/{return_id}/inspect", { params, body: action.body }),
          );
      }
    },
    onSuccess: (r) => {
      qc.setQueryData(["returns", "detail", id], r);
      qc.invalidateQueries({ queryKey: ["returns", "buyer"] });
      qc.invalidateQueries({ queryKey: ["returns", "seller"] });
      qc.invalidateQueries({ queryKey: ["orders"] });
    },
    // The return may have moved on (a timer, or the other side): show where it is now.
    onError: () => qc.invalidateQueries({ queryKey: ["returns", "detail", id] }),
  });
}
