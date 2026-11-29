"use client";

import { ShieldCheck } from "lucide-react";
import Link from "next/link";

import { RequireAuth } from "@/components/auth/require-auth";
import { Logo } from "@/components/brand/logo";
import { UserMenu } from "@/components/layout/user-menu";

export function AdminArea({ children }: { children: React.ReactNode }) {
  return (
    <RequireAuth role="admin">
      {() => (
        <div className="flex min-h-dvh flex-col">
          <header className="border-border bg-surface sticky top-0 z-30 border-b">
            <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-4">
              <Link
                href="/admin/sellers"
                className="flex items-center gap-2"
                aria-label="Admin home"
              >
                <Logo withText={false} />
                <span className="flex items-center gap-1 font-semibold">
                  <ShieldCheck className="text-primary size-4" aria-hidden /> Admin
                </span>
              </Link>
              <nav aria-label="Admin" className="flex gap-1 text-sm">
                <Link
                  href="/admin/sellers"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Seller verification
                </Link>
                <Link
                  href="/admin/reports"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Reports
                </Link>
              </nav>
              <div className="ml-auto">
                <UserMenu />
              </div>
            </div>
          </header>
          <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
        </div>
      )}
    </RequireAuth>
  );
}
