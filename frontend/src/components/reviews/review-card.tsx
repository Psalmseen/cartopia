import { BadgeCheck, Store } from "lucide-react";
import type { ReactNode } from "react";

import { Stars } from "@/components/reviews/stars";
import type { Review } from "@/lib/reviews";
import { dayOf } from "@/lib/time";

/** One review as everyone sees it, with the seller's reply. */
export function ReviewCard({ review: r, children }: { review: Review; children?: ReactNode }) {
  return (
    <article aria-label={`Review by ${r.reviewer}`} className="flex flex-col gap-2 py-4">
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <Stars rating={r.rating} />
        <span className="text-sm font-semibold">{r.reviewer}</span>
        <span className="text-success inline-flex items-center gap-1 text-xs font-medium">
          <BadgeCheck className="size-3.5" aria-hidden /> Verified purchase
        </span>
      </div>
      <p className="text-muted text-xs">
        {dayOf(r.created_at)}
        {r.edited_at && " · edited"}
        {r.variant_label !== "Default" && ` · ${r.variant_label}`}
      </p>
      {r.comment && <p className="text-sm break-words whitespace-pre-wrap">{r.comment}</p>}
      {r.photos.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {r.photos.map((p) => (
            <a key={p.id} href={p.url} target="_blank" rel="noreferrer">
              {/* eslint-disable-next-line @next/next/no-img-element -- review photo */}
              <img
                src={p.thumb_url}
                alt="Review photo"
                className="size-20 rounded-md object-cover"
              />
            </a>
          ))}
        </div>
      )}
      {r.seller_reply && (
        <div className="bg-surface-muted rounded-md p-3 text-sm">
          <p className="mb-1 flex items-center gap-1.5 text-xs font-semibold">
            <Store className="size-3.5" aria-hidden /> Seller&apos;s reply · {dayOf(r.replied_at)}
          </p>
          <p className="break-words whitespace-pre-wrap">{r.seller_reply}</p>
        </div>
      )}
      {children}
    </article>
  );
}
