"use client";

import { ImagePlus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { StarInput } from "@/components/reviews/stars";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Textarea } from "@/components/ui/input";
import { messageOf } from "@/lib/api/errors";
import { MAX_PHOTOS, useSaveReview, type MyReview, type ReviewedItem } from "@/lib/reviews";

export function ItemSummary({ item }: { item: ReviewedItem }) {
  return (
    <div className="flex items-center gap-3">
      {item.thumb_url ? (
        // eslint-disable-next-line @next/next/no-img-element -- API thumbnail
        <img src={item.thumb_url} alt="" className="size-14 rounded-md object-cover" />
      ) : (
        <span className="bg-surface-muted size-14 rounded-md" />
      )}
      <div className="min-w-0">
        <p className="line-clamp-2 text-sm font-medium">{item.title}</p>
        <p className="text-muted text-xs">
          {item.variant_label !== "Default" && `${item.variant_label} · `}
          {item.store_name}
        </p>
      </div>
    </div>
  );
}

function Thumb({ src, onRemove }: { src: string; onRemove: () => void }) {
  return (
    <span className="relative">
      {/* eslint-disable-next-line @next/next/no-img-element -- review photo */}
      <img src={src} alt="Your photo" className="size-16 rounded-md object-cover" />
      <button
        type="button"
        onClick={onRemove}
        aria-label="Remove photo"
        className="bg-surface border-border absolute -top-1.5 -right-1.5 rounded-full border p-0.5"
      >
        <X className="size-3.5" aria-hidden />
      </button>
    </span>
  );
}

/** Stars (required), a comment and up to four photos. Pass `review` to edit one. */
export function ReviewForm({
  item,
  review,
  onDone,
  children,
}: {
  item: ReviewedItem;
  review?: MyReview;
  onDone: () => void;
  /** Extra buttons beside "Submit". */
  children?: ReactNode;
}) {
  const [rating, setRating] = useState(review?.rating ?? 0);
  const [comment, setComment] = useState(review?.comment ?? "");
  const [files, setFiles] = useState<File[]>([]);
  const [removed, setRemoved] = useState<string[]>([]);
  const [reviewId, setReviewId] = useState(review?.id);
  const picker = useRef<HTMLInputElement>(null);
  const [done] = useState(() => new Set<File | string>());
  const save = useSaveReview();
  const previews = useMemo(() => files.map((f) => URL.createObjectURL(f)), [files]);
  useEffect(() => () => previews.forEach((url) => URL.revokeObjectURL(url)), [previews]);
  const kept = review?.photos.filter((p) => !removed.includes(p.id)) ?? [];
  const room = MAX_PHOTOS - kept.length - files.length;

  return (
    <form
      className="flex flex-col gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!rating) return;
        save.mutate(
          {
            orderItemId: item.order_item_id,
            reviewId,
            draft: { rating, comment: comment.trim(), files, removed },
            saved: setReviewId,
            done,
          },
          { onSuccess: onDone },
        );
      }}
    >
      {save.error && <Alert tone="danger">{messageOf(save.error)}</Alert>}
      <ItemSummary item={item} />
      <StarInput value={rating} onChange={setRating} />
      <Field label="Your review" optional>
        <Textarea
          maxLength={2000}
          placeholder="How is the quality? Does it match the description?"
          value={comment}
          onChange={(e) => setComment(e.target.value)}
        />
      </Field>
      <div className="flex flex-wrap items-center gap-3">
        {kept.map((p) => (
          <Thumb key={p.id} src={p.thumb_url} onRemove={() => setRemoved([...removed, p.id])} />
        ))}
        {previews.map((url, i) => (
          <Thumb key={url} src={url} onRemove={() => setFiles(files.filter((_, n) => n !== i))} />
        ))}
        {room > 0 && (
          <Button variant="secondary" size="sm" onClick={() => picker.current?.click()}>
            <ImagePlus aria-hidden /> Add photos
          </Button>
        )}
        <input
          ref={picker}
          type="file"
          accept="image/jpeg,image/png,image/webp"
          multiple
          aria-label="Add review photos"
          className="hidden"
          onChange={(e) => {
            setFiles([...files, ...Array.from(e.target.files ?? []).slice(0, room)]);
            e.target.value = "";
          }}
        />
      </div>
      <p className="text-muted text-xs">
        Your first name and initial are shown with your review. It&apos;s marked as a verified
        purchase.
      </p>
      <div className="flex flex-wrap items-center justify-end gap-2">
        {children}
        <Button type="submit" disabled={!rating} loading={save.isPending}>
          {review ? "Save changes" : "Submit review"}
        </Button>
      </div>
    </form>
  );
}
