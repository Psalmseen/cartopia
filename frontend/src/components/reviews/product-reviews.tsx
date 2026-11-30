"use client";

import { useState } from "react";

import { ReviewCard } from "@/components/reviews/review-card";
import { Stars } from "@/components/reviews/stars";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useProductReviews } from "@/lib/reviews";
import { cn } from "@/lib/utils";

/** The reviews section of a product page: average, breakdown (also the filter) and the list. */
export function ProductReviews({ slug }: { slug: string }) {
  const [page, setPage] = useState(1);
  const [rating, setRating] = useState<number | null>(null);
  const { data, error } = useProductReviews(slug, page, rating);
  const pick = (value: number | null) => {
    setRating(value);
    setPage(1);
  };

  return (
    <section
      id="reviews"
      aria-labelledby="reviews-title"
      className="flex scroll-mt-24 flex-col gap-3"
    >
      <h2 id="reviews-title" className="text-lg font-semibold">
        Reviews
      </h2>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        !error && <Spinner />
      ) : !data.summary.count ? (
        <p className="text-muted text-sm">
          No reviews yet. Only buyers who received this item can write one.
        </p>
      ) : (
        <div className="grid gap-6 md:grid-cols-[16rem_1fr]">
          <div className="flex flex-col gap-3">
            <div className="flex items-center gap-3">
              <span className="text-4xl font-bold tabular-nums">
                {data.summary.average!.toFixed(1)}
              </span>
              <span>
                <Stars rating={data.summary.average!} />
                <span className="text-muted block text-sm">
                  {data.summary.count} review{data.summary.count > 1 ? "s" : ""}
                </span>
              </span>
            </div>
            <ul aria-label="Filter by stars" className="flex flex-col">
              {[5, 4, 3, 2, 1].map((stars) => {
                const count = data.summary.distribution[stars] ?? 0;
                return (
                  <li key={stars}>
                    <button
                      type="button"
                      disabled={!count}
                      aria-pressed={rating === stars}
                      onClick={() => pick(rating === stars ? null : stars)}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-sm disabled:opacity-50",
                        rating === stars ? "bg-primary-soft" : "enabled:hover:bg-surface-muted",
                      )}
                    >
                      <span className="w-12 text-left">{stars} star</span>
                      <span className="bg-surface-muted h-2 flex-1 overflow-hidden rounded-full">
                        <span
                          className="bg-accent block h-full"
                          style={{ width: `${(count / data.summary.count) * 100}%` }}
                        />
                      </span>
                      <span className="text-muted w-6 text-right tabular-nums">{count}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
          <div>
            <div className="divide-border divide-y">
              {data.items.map((r) => (
                <ReviewCard key={r.id} review={r} />
              ))}
            </div>
            {data.pages > 1 && (
              <div className="flex items-center gap-3 pt-2 text-sm">
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page <= 1}
                  onClick={() => setPage(page - 1)}
                >
                  Newer
                </Button>
                <span className="text-muted">
                  Page {page} of {data.pages}
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={page >= data.pages}
                  onClick={() => setPage(page + 1)}
                >
                  Older
                </Button>
              </div>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
