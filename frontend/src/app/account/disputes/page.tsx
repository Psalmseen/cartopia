"use client";

import { DisputeList } from "@/components/disputes/dispute-list";
import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useDisputes } from "@/lib/disputes";

export default function MyDisputesPage() {
  const { data, error } = useDisputes("buyer");
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Problem reports</h1>
      <DisputeList
        disputes={data}
        base="/account/disputes"
        show="store"
        empty="Problems you report from an order appear here."
      />
    </div>
  );
}
