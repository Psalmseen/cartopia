"use client";

import { useSyncExternalStore } from "react";

const subscribe = () => () => {};

/** False on the server and during hydration, true afterwards. Browser-only data (the signed-in
 *  user, unread counts) must wait for it: a part of the page that hydrates late could otherwise
 *  render with data the server never had, and React would reject the markup. */
export function useHydrated() {
  return useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
}
