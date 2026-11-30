"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { chatKeys } from "@/lib/chat";

export type DealCard = Schemas["DealCard"];
export type Quote = Schemas["QuoteOut"];
export type DealResult = Schemas["DealResult"];

/** The card's status, treating one past its deadline as over even before the timer runs. */
export function cardStatus(card: DealCard, now = Date.now()): string {
  const lapsed = card.expires_at && new Date(card.expires_at).getTime() <= now;
  return lapsed && ["pending", "open", "active"].includes(card.status) ? "expired" : card.status;
}

/** The first-payment amount for a share of the total, rounded up to the kobo like the API. */
export function firstPayment(total: number, percent: number): number {
  return Math.ceil((total * percent) / 100);
}

function useRefresh() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: chatKeys.all });
    qc.invalidateQueries({ queryKey: ["seller", "requests"] });
    qc.invalidateQueries({ queryKey: ["quote"] });
  };
}

export type NewDeal =
  { kind: "request"; body: Schemas["RequestIn"] } | { kind: "offer"; body: Schemas["OfferIn"] };

export function useStartDeal() {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: (deal: NewDeal) =>
      unwrap(
        deal.kind === "request"
          ? api.POST("/api/v1/availability-requests", { body: deal.body })
          : api.POST("/api/v1/offers", { body: deal.body }),
      ),
    onSuccess: refresh,
  });
}

export type DealAction =
  | { type: "cancel_request" }
  | { type: "confirm"; body: Schemas["ConfirmIn"] }
  | { type: "decline_request"; body: Schemas["DeclineIn"] }
  | { type: "accept"; body: Schemas["AcceptIn"] }
  | { type: "counter"; body: Schemas["CounterIn"] }
  | { type: "decline" | "withdraw" }
  | { type: "dismiss_quote" };

/** Everything that can be done to the request, offer or quote behind a card. */
export function useDealAction(id: string) {
  const refresh = useRefresh();
  return useMutation({
    mutationFn: async (action: DealAction): Promise<unknown> => {
      const request = { params: { path: { request_id: id } } };
      const offer = { params: { path: { offer_id: id } } };
      switch (action.type) {
        case "cancel_request":
          return unwrap(api.POST("/api/v1/availability-requests/{request_id}/cancel", request));
        case "confirm":
          return unwrap(
            api.POST("/api/v1/seller/availability-requests/{request_id}/confirm", {
              ...request,
              body: action.body,
            }),
          );
        case "decline_request":
          return unwrap(
            api.POST("/api/v1/seller/availability-requests/{request_id}/decline", {
              ...request,
              body: action.body,
            }),
          );
        case "accept":
          return unwrap(
            api.POST("/api/v1/offers/{offer_id}/accept", { ...offer, body: action.body }),
          );
        case "counter":
          return unwrap(
            api.POST("/api/v1/offers/{offer_id}/counter", { ...offer, body: action.body }),
          );
        case "decline":
          return unwrap(api.POST("/api/v1/offers/{offer_id}/decline", offer));
        case "withdraw":
          return unwrap(api.POST("/api/v1/offers/{offer_id}/withdraw", offer));
        case "dismiss_quote":
          return unwrap(
            api.POST("/api/v1/quotes/{quote_id}/cancel", { params: { path: { quote_id: id } } }),
          );
      }
    },
    // Also after a failure: the card may be out of date.
    onSettled: refresh,
  });
}

export function useQuote(id: string) {
  return useQuery({
    queryKey: ["quote", id],
    queryFn: () =>
      unwrap(api.GET("/api/v1/quotes/{quote_id}", { params: { path: { quote_id: id } } })),
  });
}

export const checkoutQuote = (id: string, body: Schemas["QuoteCheckoutIn"]) =>
  unwrap(
    api.POST("/api/v1/quotes/{quote_id}/checkout", { params: { path: { quote_id: id } }, body }),
  );

export function useSellerRequests() {
  return useQuery({
    queryKey: ["seller", "requests"],
    refetchInterval: 30_000,
    queryFn: () => unwrap(api.GET("/api/v1/seller/requests")),
  });
}

export function usePolicies() {
  return useQuery({
    queryKey: ["seller", "policies"],
    queryFn: () => unwrap(api.GET("/api/v1/seller/policies")),
  });
}

export function useSavePolicies() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (cancellation_fee_pct: number) =>
      unwrap(api.PUT("/api/v1/seller/policies", { body: { cancellation_fee_pct } })),
    onSuccess: (data) => qc.setQueryData(["seller", "policies"], data),
  });
}
