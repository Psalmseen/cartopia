"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

export type Review = Schemas["ReviewOut"];
export type MyReview = Schemas["MyReview"];
export type ReviewedItem = Schemas["ReviewedItem"];
export type SellerReview = Schemas["SellerReview"];

export const MAX_PHOTOS = 4;
export const STAR_WORDS = ["", "Poor", "Fair", "Good", "Very good", "Excellent"];

export function useProductReviews(slug: string, page: number, rating: number | null) {
  return useQuery({
    queryKey: ["reviews", "product", slug, page, rating],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{slug}/reviews", {
          params: { path: { slug }, query: { page, rating: rating ?? undefined } },
        }),
      ),
  });
}

export function useReviewPrompts(enabled: boolean) {
  return useQuery({
    queryKey: ["reviews", "prompts"],
    enabled,
    staleTime: 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/me/review-prompts")),
  });
}

export function useAnswerPrompt() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: "later" | "dismiss" }) =>
      unwrap(
        api.PATCH("/api/v1/me/review-prompts/{prompt_id}", {
          params: { path: { prompt_id: id } },
          body: { action },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reviews", "prompts"] }),
  });
}

export function useMyReviews(enabled = true) {
  return useQuery({
    queryKey: ["reviews", "mine"],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/me/reviews")),
  });
}

async function uploadPhoto(reviewId: string, file: File): Promise<MyReview> {
  const form = new FormData();
  form.append("file", file);
  const send = () =>
    fetch(apiUrl(`/api/v1/reviews/${reviewId}/photos`), {
      method: "POST",
      body: form,
      credentials: "include",
    });
  let res: Response;
  try {
    res = await send();
    if (res.status === 401 && (await refreshSession())) res = await send();
  } catch {
    throw new ApiError(0, { detail: "Couldn't upload the photo. Check your connection." });
  }
  const body = await res.json().catch(() => undefined);
  if (!res.ok) throw new ApiError(res.status, body);
  return body as MyReview;
}

export type ReviewDraft = {
  rating: number;
  comment: string;
  /** New photos to upload. */
  files: File[];
  /** Existing photos to take off. */
  removed: string[];
};

/** Write or change a review, then its photos. `saved` remembers a review that was stored before
 *  a photo failed, so trying again edits it instead of writing a second one. */
export function useSaveReview() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (input: {
      orderItemId: string;
      reviewId?: string;
      draft: ReviewDraft;
      saved: (id: string) => void;
      /** Photo changes that already went through, so a retry doesn't repeat them. */
      done: Set<File | string>;
    }) => {
      const { rating, comment, files, removed } = input.draft;
      const review = await unwrap(
        input.reviewId
          ? api.PATCH("/api/v1/reviews/{review_id}", {
              params: { path: { review_id: input.reviewId } },
              body: { rating, comment },
            })
          : api.POST("/api/v1/reviews", {
              body: { order_item_id: input.orderItemId, rating, comment },
            }),
      );
      input.saved(review.id);
      for (const photoId of removed.filter((id) => !input.done.has(id))) {
        await unwrap(
          api.DELETE("/api/v1/reviews/{review_id}/photos/{photo_id}", {
            params: { path: { review_id: review.id, photo_id: photoId } },
          }),
        );
        input.done.add(photoId);
      }
      for (const file of files.filter((f) => !input.done.has(f))) {
        await uploadPhoto(review.id, file);
        input.done.add(file);
      }
      return review;
    },
    // Only on success: after a failed photo the form must stay open to try again.
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reviews"] }),
  });
}

export function useSellerReviews(unanswered: boolean) {
  return useQuery({
    queryKey: ["reviews", "seller", unanswered],
    queryFn: () => unwrap(api.GET("/api/v1/seller/reviews", { params: { query: { unanswered } } })),
  });
}

export function useReply() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: string; body: string }) =>
      unwrap(
        api.POST("/api/v1/seller/reviews/{review_id}/reply", {
          params: { path: { review_id: id } },
          body: { body },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reviews", "seller"] }),
  });
}
