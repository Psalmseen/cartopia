"use client";

import { ChevronRight } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { VerificationBadge } from "@/components/seller/verification-badge";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { useAdminSellers } from "@/lib/admin";
import { messageOf } from "@/lib/api/errors";
import type { VerificationStatus } from "@/lib/seller";
import { cn } from "@/lib/utils";

const TABS: { value: VerificationStatus; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "verified", label: "Verified" },
  { value: "rejected", label: "Rejected" },
  { value: "draft", label: "Not submitted" },
];

const fmt = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("en-NG", { dateStyle: "medium", timeStyle: "short" }) : "—";

export default function AdminSellersPage() {
  const [status, setStatus] = useState<VerificationStatus>("pending");
  const { data, isPending, error } = useAdminSellers(status);

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Seller verification</h1>
      <div role="tablist" className="border-border flex gap-1 overflow-x-auto border-b">
        {TABS.map((t) => (
          <button
            key={t.value}
            role="tab"
            aria-selected={status === t.value}
            onClick={() => setStatus(t.value)}
            className={cn(
              "-mb-px border-b-2 px-3 py-2 text-sm font-medium whitespace-nowrap",
              status === t.value
                ? "border-primary text-primary"
                : "text-muted hover:text-foreground border-transparent",
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {isPending ? (
        <Spinner />
      ) : data?.length === 0 ? (
        <p className="text-muted py-10 text-center text-sm">No sellers here.</p>
      ) : (
        <Card className="divide-border divide-y overflow-hidden">
          {data?.map((s) => (
            <Link
              key={s.id}
              href={`/admin/sellers/${s.id}`}
              className="hover:bg-surface-muted flex items-center gap-4 p-4"
            >
              <div className="min-w-0 flex-1">
                <p className="font-medium">{s.store_name}</p>
                <p className="text-muted truncate text-sm">
                  {s.owner_name} · {s.owner_email} · {s.state}
                </p>
              </div>
              <div className="text-muted hidden text-right text-xs sm:block">
                <VerificationBadge status={s.verification_status} />
                <p className="mt-1">Submitted {fmt(s.submitted_at)}</p>
              </div>
              <ChevronRight className="text-muted size-4" aria-hidden />
            </Link>
          ))}
        </Card>
      )}
    </div>
  );
}
