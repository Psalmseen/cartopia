"use client";

import { useSyncExternalStore } from "react";

import { storeFromHost } from "@/lib/storefront-host";

const never = () => () => {};

/** The store whose own address (slug.cartopia.com.ng) this page is on, else null: the
 *  marketplace, a seller's own domain, or while the page is still rendering on the server. */
export function useHostStore(): string | null {
  return useSyncExternalStore(
    never,
    () => storeFromHost(window.location.host),
    () => null,
  );
}
