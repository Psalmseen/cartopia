"use client";

import { AdminPaymentsStrip } from "@/components/layout/payments-notice";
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
          <AdminPaymentsStrip />
          <header className="border-border bg-surface sticky top-0 z-30 border-b">
            <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 px-4 md:h-16">
              <Link
                href="/admin/sellers"
                className="flex h-14 items-center gap-2 md:h-auto"
                aria-label="Admin home"
              >
                <Logo withText={false} />
                <span className="flex items-center gap-1 font-semibold">
                  <ShieldCheck className="text-primary size-4" aria-hidden /> Admin
                </span>
              </Link>
              <nav
                aria-label="Admin"
                className="order-last -mx-2 flex w-[calc(100%+1rem)] gap-1 overflow-x-auto pb-2 text-sm whitespace-nowrap md:order-none md:mx-0 md:w-auto md:pb-0"
              >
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
                <Link
                  href="/admin/reviews"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Reviews
                </Link>
                <Link
                  href="/admin/disputes"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Disputes
                </Link>
                <Link
                  href="/admin/orders"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Orders
                </Link>
                <Link
                  href="/admin/commission"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Commission
                </Link>
                <Link
                  href="/admin/settings"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Settings
                </Link>
                <Link
                  href="/admin/pilot"
                  className="hover:bg-surface-muted rounded-md px-3 py-1.5 font-medium"
                >
                  Pilot
                </Link>
              </nav>
              <div className="ml-auto shrink-0">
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
