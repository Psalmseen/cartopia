"use client";

import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";
import { CommerceShell } from "@/components/checkout/commerce-shell";

export function CheckoutArea({ children }: { children: ReactNode }) {
  return <RequireAuth>{() => <CommerceShell>{children}</CommerceShell>}</RequireAuth>;
}
