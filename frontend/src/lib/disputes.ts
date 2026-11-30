"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

export type Dispute = Schemas["DisputeOut"];
export type DisputeSummary = Schemas["DisputeSummary"];
export type DisputeStatus = Schemas["DisputeStatus"];
export type DisputeReason = Schemas["DisputeReason"];
export type Remedy = Schemas["Remedy"];
export type AdminState = "escalated" | "open" | "all";
/** Sent as the `data` field of the multipart form (so it isn't in the generated types). */
export type NewDispute = {
  seller_order_id: string;
  reason: DisputeReason;
  description: string;
  items: Schemas["ReturnLine"][];
};

export const DISPUTE_STATUS: Record<
  DisputeStatus,
  [string, "neutral" | "info" | "warning" | "success" | "danger"]
> = {
  awaiting_seller: ["Waiting for seller", "warning"],
  awaiting_buyer: ["Waiting for buyer", "warning"],
  replacing: ["Replacement", "info"],
  escalated: ["Cartopia is reviewing", "info"],
  resolved_buyer: ["Resolved for buyer", "success"],
  resolved_seller: ["Resolved for seller", "neutral"],
  closed: ["Closed", "neutral"],
};

export const DISPUTE_REASONS: Record<DisputeReason, string> = {
  damaged: "It arrived damaged",
  wrong_item: "I got the wrong item",
  missing_parts: "Parts are missing",
  not_as_described: "It isn't as described",
  not_delivered: "It never arrived",
};

export const REMEDY: Record<Remedy, string> = {
  return_refund: "Send it back for a refund",
  refund: "Refund without sending it back",
  partial_refund: "Partial refund",
  replacement: "Replacement",
};

export const EVIDENCE_TYPES =
  "image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm";

async function postFiles(path: string, form: FormData): Promise<Dispute> {
  const send = () => fetch(apiUrl(path), { method: "POST", body: form, credentials: "include" });
  let res: Response;
  try {
    res = await send();
    if (res.status === 401 && (await refreshSession())) res = await send();
  } catch {
    throw new ApiError(0, { detail: "Couldn't upload. Check your connection and try again." });
  }
  const body = await res.json().catch(() => undefined);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as Dispute;
}

export function useDisputeOptions(sellerOrderId: string) {
  return useQuery({
    queryKey: ["disputes", "options", sellerOrderId],
    enabled: !!sellerOrderId,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/me/seller-orders/{seller_order_id}/dispute-options", {
          params: { path: { seller_order_id: sellerOrderId } },
        }),
      ),
  });
}

export function useOpenDispute() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ data, files }: { data: NewDispute; files: File[] }) => {
      const form = new FormData();
      form.append("data", JSON.stringify(data));
      files.forEach((file) => form.append("files", file));
      return postFiles("/api/v1/disputes", form);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["disputes"] });
      qc.invalidateQueries({ queryKey: ["orders"] });
    },
  });
}

export function useDisputes(side: "buyer" | "seller" | "admin", state: AdminState = "all") {
  return useQuery({
    queryKey: ["disputes", side, state],
    refetchInterval: 30_000,
    queryFn: () => {
      if (side === "buyer") return unwrap(api.GET("/api/v1/me/disputes"));
      if (side === "seller") {
        return unwrap(
          api.GET("/api/v1/seller/disputes", { params: { query: { open: state === "open" } } }),
        );
      }
      return unwrap(api.GET("/api/v1/admin/disputes", { params: { query: { state } } }));
    },
  });
}

export function useDispute(id: string) {
  return useQuery({
    queryKey: ["disputes", "detail", id],
    refetchInterval: 15_000, // the other side may reply
    queryFn: () =>
      unwrap(api.GET("/api/v1/disputes/{dispute_id}", { params: { path: { dispute_id: id } } })),
  });
}

export function useRelatedChat(id: string, enabled: boolean) {
  return useQuery({
    queryKey: ["disputes", "chat", id],
    enabled,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/admin/disputes/{dispute_id}/chat", {
          params: { path: { dispute_id: id } },
        }),
      ),
  });
}

export type DisputeAction =
  | { type: "accept" | "withdraw" | "confirm_replacement" }
  | { type: "reject" | "escalate"; note: string }
  | { type: "propose"; body: Schemas["ProposeIn"] }
  | { type: "send_replacement"; body: Schemas["ReplacementIn"] }
  | { type: "resolve"; body: Schemas["RulingIn"] }
  | { type: "message"; body: string }
  | { type: "evidence"; files: File[] };

export function useDisputeAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: DisputeAction) => {
      const params = { path: { dispute_id: id } };
      switch (action.type) {
        case "accept":
          return unwrap(api.POST("/api/v1/disputes/{dispute_id}/accept", { params }));
        case "withdraw":
          return unwrap(api.POST("/api/v1/disputes/{dispute_id}/withdraw", { params }));
        case "confirm_replacement":
          return unwrap(api.POST("/api/v1/disputes/{dispute_id}/replacement-received", { params }));
        case "reject":
          return unwrap(
            api.POST("/api/v1/disputes/{dispute_id}/reject", {
              params,
              body: { note: action.note },
            }),
          );
        case "escalate":
          return unwrap(
            api.POST("/api/v1/disputes/{dispute_id}/escalate", {
              params,
              body: { note: action.note },
            }),
          );
        case "propose":
          return unwrap(
            api.POST("/api/v1/disputes/{dispute_id}/propose", { params, body: action.body }),
          );
        case "send_replacement":
          return unwrap(
            api.POST("/api/v1/disputes/{dispute_id}/replacement-sent", {
              params,
              body: action.body,
            }),
          );
        case "resolve":
          return unwrap(
            api.POST("/api/v1/admin/disputes/{dispute_id}/resolve", { params, body: action.body }),
          );
        case "message":
          return unwrap(
            api.POST("/api/v1/disputes/{dispute_id}/messages", {
              params,
              body: { body: action.body },
            }),
          );
        case "evidence": {
          const form = new FormData();
          action.files.forEach((file) => form.append("files", file));
          return postFiles(`/api/v1/disputes/${id}/evidence`, form);
        }
      }
    },
    onSuccess: (d) => {
      qc.setQueryData(["disputes", "detail", id], d);
      for (const side of ["buyer", "seller", "admin"]) {
        qc.invalidateQueries({ queryKey: ["disputes", side] });
      }
      qc.invalidateQueries({ queryKey: ["orders"] });
      qc.invalidateQueries({ queryKey: ["returns"] });
    },
    // It may have moved on meanwhile: show where it is now.
    onError: () => qc.invalidateQueries({ queryKey: ["disputes", "detail", id] }),
  });
}
