"use client";

import { Star } from "lucide-react";
import { useState } from "react";

import { ReviewCard } from "@/components/reviews/review-card";
import { ItemSummary, ReviewForm } from "@/components/reviews/review-form";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Dialog } from "@/components/ui/dialog";
import { PageSpinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useMyReviews, type MyReview, type ReviewedItem } from "@/lib/reviews";

export default function MyReviewsPage() {
  const { data, error } = useMyReviews();
  const [open, setOpen] = useState<{ item: ReviewedItem; review?: MyReview } | null>(null);
  if (error) return <Alert tone="danger">{messageOf(error)}</Alert>;
  if (!data) return <PageSpinner />;

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">My reviews</h1>
      {!data.waiting.length && !data.written.length && (
        <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
          <Star className="size-8" aria-hidden />
          Items you receive can be reviewed here.
        </Card>
      )}
      {data.waiting.length > 0 && (
        <Card>
          <CardContent>
            <h2 className="font-semibold">Waiting for your review</h2>
            <ul className="divide-border divide-y">
              {data.waiting.map((item) => (
                <li key={item.order_item_id} className="flex items-center gap-3 py-3">
                  <div className="min-w-0 flex-1">
                    <ItemSummary item={item} />
                  </div>
                  <Button size="sm" onClick={() => setOpen({ item })}>
                    Review
                  </Button>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
      {data.written.map((review) => (
        <Card key={review.id}>
          <CardContent>
            <ItemSummary item={review.item} />
            {review.hidden_reason && (
              <Alert tone="warning" className="mt-3" title="Removed by Cartopia">
                {review.hidden_reason}
              </Alert>
            )}
            <ReviewCard review={review}>
              {review.editable && (
                <Button
                  size="sm"
                  variant="secondary"
                  className="self-start"
                  onClick={() => setOpen({ item: review.item, review })}
                >
                  Edit
                </Button>
              )}
            </ReviewCard>
          </CardContent>
        </Card>
      ))}
      {open && (
        <Dialog open onClose={() => setOpen(null)} title={open.review ? "Edit review" : "Review"}>
          <ReviewForm item={open.item} review={open.review} onDone={() => setOpen(null)} />
        </Dialog>
      )}
    </div>
  );
}
