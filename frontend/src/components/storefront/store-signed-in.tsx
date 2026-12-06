"use client";

import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";

/** Sends a signed-out shopper to the store's own sign-in and brings them back. */
export function StoreSignedIn({ children }: { children: ReactNode }) {
  return <RequireAuth>{() => children}</RequireAuth>;
}
