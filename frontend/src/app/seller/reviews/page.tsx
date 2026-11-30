"use client";

import { Star } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { ReviewCard } from "@/components/reviews/review-card";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { messageOf } from "@/lib/api/errors";
import { useReply, useSellerReviews, type SellerReview } from "@/lib/reviews";
import { cn } from "@/lib/utils";

function Reply({ review }: { review: SellerReview }) {
  const [open, setOpen] = useState(false);
  const [body, setBody] = useState("");
  const reply = useReply();
  if (review.seller_reply) return null;
  if (!open) {
    return (
      <Button size="sm" variant="secondary" className="self-start" onClick={() => setOpen(true)}>
        Reply
      </Button>
    );
  }
  return (
    <form
      className="flex flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        reply.mutate({ id: review.id, body: body.trim() });
      }}
    >
      {reply.error && <Alert tone="danger">{messageOf(reply.error)}</Alert>}
      <Field label="Your public reply" hint="You can reply once, and it can't be edited.">
        <Textarea maxLength={1000} value={body} onChange={(e) => setBody(e.target.value)} />
      </Field>
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={body.trim().length < 2} loading={reply.isPending}>
          Post reply
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>
          Cancel
        </Button>
      </div>
    </form>
  );
}

export default function SellerReviewsPage() {
  const [unanswered, setUnanswered] = useState(false);
  const { data, error } = useSellerReviews(unanswered);
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Reviews</h1>
      <div role="tablist" className="flex gap-1">
        {[false, true].map((value) => (
          <button
            key={String(value)}
            role="tab"
            aria-selected={unanswered === value}
            onClick={() => setUnanswered(value)}
            className={cn(
              "rounded-full px-3 py-1.5 text-sm font-medium",
              unanswered === value
                ? "bg-primary text-primary-foreground"
                : "text-muted hover:bg-surface-muted",
            )}
          >
            {value ? "Not replied" : "All"}
          </button>
        ))}
      </div>
      {error && <Alert tone="danger">{messageOf(error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : !data.length ? (
        <Card className="text-muted flex flex-col items-center gap-2 px-6 py-12 text-center text-sm">
          <Star className="size-8" aria-hidden />
          {unanswered ? "You've replied to every review." : "Reviews from your buyers appear here."}
        </Card>
      ) : (
        data.map((review) => (
          <Card key={review.id}>
            <CardContent>
              <Link
                href={`/products/${review.product_slug}`}
                className="text-primary text-sm font-medium"
              >
                {review.product_title}
              </Link>
              <ReviewCard review={review}>
                <Reply review={review} />
              </ReviewCard>
            </CardContent>
          </Card>
        ))
      )}
    </div>
  );
}
