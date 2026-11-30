"use client";

import { useState } from "react";

import { ReturnList } from "@/components/returns/return-list";
import { Alert } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useReturns } from "@/lib/returns";
import { cn } from "@/lib/utils";

export default function SellerReturnsPage() {
  const [openOnly, setOpenOnly] = useState(true);
  const { data, error } = useReturns("seller", openOnly);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Returns</h1>
      <div role="tablist" className="flex gap-1">
        {[true, false].map((value) => (
          <button
            key={String(value)}
            role="tab"
            aria-selected={openOnly === value}
            onClick={() => setOpenOnly(value)}
            className={cn(
              "rounded-full px-3 py-1.5 text-sm font-medium",
              openOnly === value
                ? "bg-primary text-primary-foreground"
                : "text-muted hover:bg-surface-muted",
            )}
          >
            {value ? "Open" : "All"}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : (
        <ReturnList
          returns={data}
          base="/seller/returns"
          showBuyer
          empty={openOnly ? "No returns waiting." : "No returns yet."}
        />
      )}
    </div>
  );
}
