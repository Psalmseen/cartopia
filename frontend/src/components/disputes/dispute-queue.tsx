"use client";

import { useState } from "react";

import { DisputeList } from "@/components/disputes/dispute-list";
import { Alert } from "@/components/ui/alert";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useDisputes, type AdminState } from "@/lib/disputes";
import { cn } from "@/lib/utils";

const TABS = {
  seller: [
    ["open", "Open"],
    ["all", "All"],
  ],
  admin: [
    ["escalated", "To decide"],
    ["open", "Open"],
    ["all", "All"],
  ],
} satisfies Record<string, [AdminState, string][]>;

/** The seller's or admin's list of problem reports, with tabs. */
export function DisputeQueue({ side }: { side: "seller" | "admin" }) {
  const [state, setState] = useState<AdminState>(TABS[side][0][0] as AdminState);
  const { data, error } = useDisputes(side, state);
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Problem reports</h1>
      <div role="tablist" className="flex gap-1">
        {TABS[side].map(([value, label]) => (
          <button
            key={value}
            role="tab"
            aria-selected={state === value}
            onClick={() => setState(value as AdminState)}
            className={cn(
              "rounded-full px-3 py-1.5 text-sm font-medium",
              state === value
                ? "bg-primary text-primary-foreground"
                : "text-muted hover:bg-surface-muted",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : (
        <DisputeList
          disputes={data}
          base={`/${side}/disputes`}
          show={side === "seller" ? "buyer" : "both"}
          empty={state === "all" ? "No reports yet." : "Nothing waiting."}
        />
      )}
    </div>
  );
}
