"use client";

import { RequireAuth } from "@/components/auth/require-auth";
import { SellerShell } from "@/components/layout/seller-shell";

export function SellerArea({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth role="seller" redirectTo="/sell">
      {() => <SellerShell>{children}</SellerShell>}
    </RequireAuth>
  );
}
