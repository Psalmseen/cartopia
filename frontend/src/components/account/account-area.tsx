"use client";

import { RequireAuth } from "@/components/auth/require-auth";

export function AccountArea({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth>
      {() => <div className="mx-auto w-full max-w-3xl px-4 py-8">{children}</div>}
    </RequireAuth>
  );
}
