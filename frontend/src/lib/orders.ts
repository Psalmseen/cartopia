"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

export type Order = Schemas["OrderOut"];
export type SellerOrder = Schemas["SellerOrderOut"];
export type Sale = Schemas["SellerOrderDetail"];
export type Address = Schemas["AddressOut"];
export type AddressInput = Schemas["AddressIn"];
export type FulfilmentStatus = Schemas["FulfilmentStatus"];

export function useAddresses() {
  return useQuery({
    queryKey: ["addresses"],
    queryFn: () => unwrap(api.GET("/api/v1/me/addresses")),
  });
}

export function useSaveAddress() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id?: string; body: AddressInput }) =>
      unwrap(
        id
          ? api.PUT("/api/v1/me/addresses/{address_id}", {
              params: { path: { address_id: id } },
              body,
            })
          : api.POST("/api/v1/me/addresses", { body }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["addresses"] }),
  });
}

export function useDeleteAddress() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.DELETE("/api/v1/me/addresses/{address_id}", { params: { path: { address_id: id } } }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["addresses"] }),
  });
}

export function useOrders() {
  return useQuery({
    queryKey: ["orders", "mine"],
    queryFn: () => unwrap(api.GET("/api/v1/me/orders")),
  });
}

export function useOrder(id: string) {
  return useQuery({
    queryKey: ["orders", "mine", id],
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(api.GET("/api/v1/me/orders/{order_id}", { params: { path: { order_id: id } } })),
  });
}

export type BuyerAction =
  | { type: "confirm" | "cancel" | "give_up" | "cancel_late"; sellerOrderId: string }
  | { type: "not_received"; sellerOrderId: string; reason: string }
  | { type: "cancel_unpaid" };

export function useBuyerAction(orderId: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: BuyerAction) => {
      if (action.type === "cancel_unpaid") {
        return unwrap(
          api.POST("/api/v1/me/orders/{order_id}/cancel", {
            params: { path: { order_id: orderId } },
          }),
        );
      }
      const params = { path: { seller_order_id: action.sellerOrderId } };
      if (action.type === "not_received") {
        return unwrap(
          api.POST("/api/v1/me/seller-orders/{seller_order_id}/not-received", {
            params,
            body: { reason: action.reason },
          }),
        );
      }
      const url = {
        confirm: "/api/v1/me/seller-orders/{seller_order_id}/confirm-received",
        cancel: "/api/v1/me/seller-orders/{seller_order_id}/cancel",
        give_up: "/api/v1/me/seller-orders/{seller_order_id}/give-up",
        cancel_late: "/api/v1/me/seller-orders/{seller_order_id}/cancel-late",
      } as const;
      return unwrap(api.POST(url[action.type], { params }));
    },
    onSuccess: (order) => {
      qc.setQueryData(["orders", "mine", orderId], order);
      qc.invalidateQueries({ queryKey: ["reviews"] }); // a delivery can be reviewed
      qc.invalidateQueries({ queryKey: ["orders", "mine"], exact: true });
    },
  });
}

export const payAgain = (orderId: string) =>
  unwrap(api.POST("/api/v1/me/orders/{order_id}/pay", { params: { path: { order_id: orderId } } }));

export const payBalance = (orderId: string) =>
  unwrap(
    api.POST("/api/v1/me/orders/{order_id}/pay-balance", {
      params: { path: { order_id: orderId } },
    }),
  );

export function useSales(state: FulfilmentStatus | null) {
  return useQuery({
    queryKey: ["orders", "sales", state],
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/orders", { params: { query: { state: state ?? undefined } } }),
      ),
  });
}

export function useSale(id: string) {
  return useQuery({
    queryKey: ["orders", "sale", id],
    refetchInterval: 30_000,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/orders/{seller_order_id}", {
          params: { path: { seller_order_id: id } },
        }),
      ),
  });
}

export type SaleAction =
  | { type: "process" | "sourced" }
  | { type: "ship"; carrier: string; tracking: string }
  | { type: "cancel"; reason: string };

export function useSaleAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: SaleAction) => {
      const params = { path: { seller_order_id: id } };
      if (action.type === "ship") {
        return unwrap(
          api.POST("/api/v1/seller/orders/{seller_order_id}/ship", {
            params,
            body: {
              carrier: action.carrier || null,
              tracking_number: action.tracking || null,
            },
          }),
        );
      }
      if (action.type === "cancel") {
        return unwrap(
          api.POST("/api/v1/seller/orders/{seller_order_id}/cancel", {
            params,
            body: { reason: action.reason },
          }),
        );
      }
      return unwrap(
        api.POST(
          action.type === "sourced"
            ? "/api/v1/seller/orders/{seller_order_id}/sourced"
            : "/api/v1/seller/orders/{seller_order_id}/process",
          { params },
        ),
      );
    },
    onSuccess: (sale) => {
      qc.setQueryData(["orders", "sale", id], sale);
      qc.invalidateQueries({ queryKey: ["orders", "sales"] });
    },
  });
}

export const STATUS_LABEL: Record<FulfilmentStatus, string> = {
  pending_payment: "Awaiting payment",
  paid: "Paid",
  sourcing: "Getting your item",
  sourced: "Item bought",
  processing: "Being prepared",
  shipped: "On the way",
  delivered: "Delivered",
  completed: "Completed",
  cancelled: "Cancelled",
};
