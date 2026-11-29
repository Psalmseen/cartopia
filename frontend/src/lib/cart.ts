"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { useMe } from "@/lib/auth";

export type CartView = Schemas["CartView"];
export type CartLine = Schemas["CartLine"];
type GuestItem = Schemas["CartPreviewItem"];

// ---------- signed-out cart, kept in the browser until sign-in ----------

const KEY = "cartopia_cart";
const listeners = new Set<() => void>();
let cache: { raw: string | null; items: GuestItem[] } = { raw: null, items: [] };

function readGuest(): GuestItem[] {
  let raw: string | null = null;
  try {
    raw = localStorage.getItem(KEY);
  } catch {
    return cache.items;
  }
  if (raw !== cache.raw) {
    try {
      cache = { raw, items: raw ? JSON.parse(raw) : [] };
    } catch {
      cache = { raw, items: [] };
    }
  }
  return cache.items;
}

export function writeGuest(items: GuestItem[]) {
  try {
    localStorage.setItem(KEY, JSON.stringify(items.slice(0, 100)));
  } catch {
    cache = { raw: null, items };
  }
  listeners.forEach((l) => l());
}

const EMPTY: GuestItem[] = [];
const useGuestItems = () =>
  useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    readGuest,
    () => EMPTY,
  );

// ---------- one cart interface for both ----------

export const cartKey = ["cart"] as const;

export function useCart(store?: string) {
  const { data: me, isPending: meLoading } = useMe();
  const guest = useGuestItems();
  const signedIn = !!me;
  return useQuery({
    queryKey: [...cartKey, signedIn ? "account" : "guest", store ?? null, signedIn ? null : guest],
    enabled: !meLoading,
    queryFn: () =>
      unwrap(
        signedIn
          ? api.GET("/api/v1/cart", { params: { query: { store } } })
          : api.POST("/api/v1/cart/preview", {
              params: { query: { store } },
              body: { items: guest },
            }),
      ),
  });
}

export function useCartActions(store?: string) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const refresh = useCallback(() => qc.invalidateQueries({ queryKey: cartKey }), [qc]);
  const query = { store };

  const set = useMutation({
    mutationFn: async (item: { variant_id: string; quantity: number; price: number }) => {
      if (me) {
        await unwrap(
          api.PUT("/api/v1/cart/items", {
            params: { query },
            body: { variant_id: item.variant_id, quantity: item.quantity, at_least: false },
          }),
        );
        return;
      }
      const items = readGuest();
      const existing = items.find((i) => i.variant_id === item.variant_id);
      const next = {
        variant_id: item.variant_id,
        quantity: item.quantity,
        price_seen: existing?.price_seen ?? item.price,
      };
      writeGuest(
        existing
          ? items.map((i) => (i.variant_id === item.variant_id ? next : i))
          : [...items, next],
      );
    },
    onSuccess: refresh,
  });

  const remove = useMutation({
    mutationFn: async (variantId: string) => {
      if (me) {
        await unwrap(
          api.DELETE("/api/v1/cart/items/{variant_id}", {
            params: { path: { variant_id: variantId }, query },
          }),
        );
        return;
      }
      writeGuest(readGuest().filter((i) => i.variant_id !== variantId));
    },
    onSuccess: refresh,
  });

  /** The buyer accepts the new prices. */
  const acknowledge = useMutation({
    mutationFn: async (view: CartView) => {
      if (me) {
        await unwrap(api.POST("/api/v1/cart/acknowledge", { params: { query } }));
        return;
      }
      const current = new Map(
        view.groups.flatMap((g) => g.lines.map((l) => [l.variant_id, l.unit_price])),
      );
      writeGuest(
        readGuest().map((i) => ({
          ...i,
          price_seen: current.get(i.variant_id) ?? i.price_seen,
        })),
      );
    },
    onSuccess: refresh,
  });

  return { set, remove, acknowledge };
}

/** After sign-in, move the browser cart into the account. */
export async function mergeGuestCart(): Promise<boolean> {
  const items = readGuest();
  if (!items.length) return false;
  await unwrap(api.POST("/api/v1/cart/merge", { body: { items } }));
  writeGuest([]);
  return true;
}
