"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ReasonDialog } from "@/components/orders/reason-dialog";
import { ReviewCard } from "@/components/reviews/review-card";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Spinner } from "@/components/ui/spinner";
import { api, type Schemas } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { cn } from "@/lib/utils";

type Item = Schemas["AdminReview"];

export default function ModerationPage() {
  const qc = useQueryClient();
  const [hidden, setHidden] = useState(false);
  const [removing, setRemoving] = useState<Item | null>(null);
  const { data, error } = useQuery({
    queryKey: ["admin", "reviews", hidden],
    queryFn: () => unwrap(api.GET("/api/v1/admin/reviews", { params: { query: { hidden } } })),
  });
  const done = () => {
    setRemoving(null);
    qc.invalidateQueries({ queryKey: ["admin", "reviews"] });
  };
  const hide = useMutation({
    mutationFn: ({ id, reason }: { id: string; reason: string }) =>
      unwrap(
        api.POST("/api/v1/admin/reviews/{review_id}/hide", {
          params: { path: { review_id: id } },
          body: { reason },
        }),
      ),
    onSuccess: done,
  });
  const restore = useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST("/api/v1/admin/reviews/{review_id}/restore", {
          params: { path: { review_id: id } },
        }),
      ),
    onSuccess: done,
  });

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold tracking-tight">Reviews</h1>
      <div role="tablist" className="flex gap-1">
        {[false, true].map((value) => (
          <button
            key={String(value)}
            role="tab"
            aria-selected={hidden === value}
            onClick={() => setHidden(value)}
            className={cn(
              "rounded-full px-3 py-1.5 text-sm font-medium",
              hidden === value
                ? "bg-primary text-primary-foreground"
                : "text-muted hover:bg-surface-muted",
            )}
          >
            {value ? "Removed" : "Visible"}
          </button>
        ))}
      </div>
      {(error || restore.error) && <Alert tone="danger">{messageOf(error ?? restore.error)}</Alert>}
      {!data ? (
        <Spinner />
      ) : !data.length ? (
        <p className="text-muted py-10 text-center text-sm">No reviews here.</p>
      ) : (
        data.map((r) => (
          <Card key={r.id}>
            <CardContent>
              <p className="flex flex-wrap items-center gap-2 text-sm">
                <strong>{r.product_title}</strong>
                <span className="text-muted">from {r.store_name}</span>
                {r.flagged && <Badge tone="warning">Mentions outside payment</Badge>}
              </p>
              {r.hidden_reason && <p className="text-danger mt-1 text-sm">{r.hidden_reason}</p>}
              <ReviewCard review={r}>
                {r.hidden_at ? (
                  <Button
                    size="sm"
                    variant="secondary"
                    className="self-start"
                    loading={restore.isPending}
                    onClick={() => restore.mutate(r.id)}
                  >
                    Restore
                  </Button>
                ) : (
                  <Button
                    size="sm"
                    variant="ghost"
                    className="text-danger self-start"
                    onClick={() => setRemoving(r)}
                  >
                    Remove
                  </Button>
                )}
              </ReviewCard>
            </CardContent>
          </Card>
        ))
      )}
      {removing && (
        <ReasonDialog
          title="Remove this review?"
          description="It stops showing and counting towards the rating. The buyer sees your reason."
          label="Reason"
          confirm="Remove review"
          danger
          loading={hide.isPending}
          error={hide.error ? messageOf(hide.error) : null}
          onClose={() => {
            setRemoving(null);
            hide.reset();
          }}
          onConfirm={(reason) => hide.mutate({ id: removing.id, reason })}
        />
      )}
    </div>
  );
}
