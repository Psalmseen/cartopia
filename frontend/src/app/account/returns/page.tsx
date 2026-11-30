"use client";

import { ReturnList } from "@/components/returns/return-list";
import { Alert } from "@/components/ui/alert";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useReturns } from "@/lib/returns";

export default function MyReturnsPage() {
  const { data, error } = useReturns("buyer");
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">My returns</h1>
      <ReturnList
        returns={data}
        base="/account/returns"
        empty="Returns you start from an order appear here."
      />
    </div>
  );
}
