import { Check, CheckCheck, ShieldAlert } from "lucide-react";
import Link from "next/link";

import { DealCardView, type DealKind } from "@/components/offers/deal-card";
import type { Message, Side } from "@/lib/chat";
import { apiFile } from "@/lib/env";
import { formatNaira } from "@/lib/money";
import { clockTime } from "@/lib/time";
import { cn } from "@/lib/utils";

export function SafetyWarning() {
  return (
    <p
      role="note"
      className="bg-warning-soft text-warning mt-1 flex max-w-xs items-start gap-1.5 rounded-md px-2.5 py-2 text-xs font-medium"
    >
      <ShieldAlert className="mt-px size-4 shrink-0" aria-hidden />
      Payments outside Cartopia aren&apos;t protected. Pay through the app to stay covered.
    </p>
  );
}

type Product = { slug: string; title: string; price: number | null; thumb_url: string | null };

/** `own` decides which side the bubble sits on; `seen` shows the read receipt. */
export function MessageBubble({
  message: m,
  own,
  seen,
  side,
}: {
  message: Message;
  own: boolean;
  seen?: boolean;
  /** Set for a participant: request, offer and quote cards then offer actions. */
  side?: Side;
}) {
  const product = m.product as Product | null;
  return (
    <li className={cn("flex flex-col", own ? "items-end" : "items-start")}>
      {m.card ? (
        <DealCardView kind={m.type as DealKind} card={m.card} side={side} />
      ) : product ? (
        <Link
          href={`/products/${product.slug}`}
          className="border-border bg-surface hover:bg-surface-muted flex w-64 max-w-full items-center gap-3 rounded-lg border p-2"
        >
          {product.thumb_url && (
            // eslint-disable-next-line @next/next/no-img-element -- product thumbnail
            <img src={product.thumb_url} alt="" className="size-14 rounded-md object-cover" />
          )}
          <span className="min-w-0">
            <span className="text-muted block text-xs">Asking about</span>
            <span className="line-clamp-1 text-sm font-medium">{product.title}</span>
            <span className="text-sm font-semibold">{formatNaira(product.price)}</span>
          </span>
        </Link>
      ) : m.image_url ? (
        <a href={apiFile(m.image_url)} target="_blank" rel="noreferrer" className="block max-w-64">
          {/* eslint-disable-next-line @next/next/no-img-element -- private chat photo */}
          <img
            src={apiFile(m.image_url)}
            alt="Photo"
            className="border-border max-h-72 rounded-lg border"
          />
        </a>
      ) : (
        <p
          className={cn(
            "max-w-[80%] rounded-2xl px-3.5 py-2 text-sm break-words whitespace-pre-wrap",
            own
              ? "bg-primary text-primary-foreground rounded-br-sm"
              : "bg-surface border-border rounded-bl-sm border",
          )}
        >
          {m.body}
        </p>
      )}
      <span className="text-muted mt-0.5 flex items-center gap-1 text-[11px]">
        {clockTime(m.created_at)}
        {own &&
          (seen ? (
            <>
              <CheckCheck className="text-primary size-3.5" aria-hidden /> Seen
            </>
          ) : (
            <Check className="size-3.5" aria-label="Sent" />
          ))}
      </span>
      {m.flagged && <SafetyWarning />}
    </li>
  );
}
