"use client";

import { MessageCircle, MessageSquareQuote } from "lucide-react";
import Link from "next/link";

import { DealCardView, type DealKind } from "@/components/offers/deal-card";
import { Alert } from "@/components/ui/alert";
import { Card } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useSellerRequests } from "@/lib/deals";
import { shortWhen } from "@/lib/time";

export default function RequestsPage() {
  const { data, error } = useSellerRequests();
  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">Requests &amp; offers</h1>
        <p className="text-muted text-sm">Buyers waiting for your answer, oldest first.</p>
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : !data.length ? (
        <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
          <MessageSquareQuote className="size-8" aria-hidden />
          Nothing is waiting for you.
        </Card>
      ) : (
        <ul className="flex flex-wrap items-start gap-4">
          {data.map((item) => (
            <li key={item.card.id} className="flex max-w-full flex-col gap-1.5">
              <p className="flex items-center justify-between gap-3 text-sm">
                <span>
                  <strong>{item.buyer_name}</strong>{" "}
                  <span className="text-muted">· {shortWhen(item.created_at)}</span>
                </span>
                <Link
                  href={`/inbox/${item.conversation_id}`}
                  className="text-primary inline-flex items-center gap-1 font-medium"
                >
                  <MessageCircle className="size-4" aria-hidden /> Chat
                </Link>
              </p>
              <DealCardView kind={item.kind as DealKind} card={item.card} side="selling" />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
