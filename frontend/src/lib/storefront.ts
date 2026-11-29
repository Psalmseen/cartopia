"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { refreshMyStorefront } from "@/actions/storefront";
import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

export type SellerStorefront = Schemas["SellerStorefront"];
export type StorefrontInput = Schemas["StorefrontConfigIn"];
export type AssetKind = "logo" | "banner";
const key = ["seller", "storefront"] as const;

export function useMyStorefront() {
  return useQuery({ queryKey: key, queryFn: () => unwrap(api.GET("/api/v1/seller/storefront")) });
}

function useStorefrontCache() {
  const qc = useQueryClient();
  return (data: SellerStorefront) => qc.setQueryData(key, data);
}

export function useSaveStorefront() {
  const update = useStorefrontCache();
  return useMutation({
    mutationFn: (body: StorefrontInput) =>
      unwrap(api.PUT("/api/v1/seller/storefront/draft", { body })),
    onSuccess: update,
  });
}

export function usePublishStorefront() {
  const update = useStorefrontCache();
  return useMutation({
    mutationFn: async (body: StorefrontInput) => {
      await unwrap(api.PUT("/api/v1/seller/storefront/draft", { body }));
      const result = await unwrap(api.POST("/api/v1/seller/storefront/publish"));
      // Best effort: without it the live store catches up within a minute or so.
      await refreshMyStorefront().catch(() => {});
      return result;
    },
    onSuccess: update,
  });
}

export function useStoreAsset() {
  const update = useStorefrontCache();
  const upload = useMutation({
    mutationFn: async ({ kind, file }: { kind: AssetKind; file: File }) => {
      const form = new FormData();
      form.append("kind", kind);
      form.append("file", file);
      const send = () =>
        fetch(apiUrl("/api/v1/seller/storefront/assets"), {
          method: "POST",
          body: form,
          credentials: "include",
        });
      let res: Response;
      try {
        res = await send();
        if (res.status === 401 && (await refreshSession())) res = await send();
      } catch {
        throw new ApiError(0, { detail: "Upload failed. Check your connection and try again." });
      }
      const body = await res.json().catch(() => undefined);
      if (!res.ok) throw new ApiError(res.status, body);
      return body as SellerStorefront;
    },
    onSuccess: update,
  });
  const remove = useMutation({
    mutationFn: (kind: AssetKind) =>
      unwrap(api.DELETE("/api/v1/seller/storefront/assets/{kind}", { params: { path: { kind } } })),
    onSuccess: update,
  });
  return { upload, remove };
}
