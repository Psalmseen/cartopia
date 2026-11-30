"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { refreshMyStorefront } from "@/actions/storefront";
import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

export type SellerStorefront = Schemas["SellerStorefront"];
export type StorefrontInput = Schemas["StorefrontConfigIn"];
export type AssetKind = "logo" | "banner";
export type Section = NonNullable<StorefrontInput["sections"]>[number];
export type SectionType = Section["type"];
export type SectionOptions = Schemas["SectionOptions"];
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

// ---------- premium ----------

export function useSectionOptions(enabled: boolean) {
  return useQuery({
    queryKey: ["seller", "storefront", "options"],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/seller/storefront/options")),
  });
}

/** What unsaved sections would show. Keeps the last answer while the next one loads. */
export function useSectionPreview(sections: Section[], enabled: boolean) {
  return useQuery({
    queryKey: ["seller", "storefront", "preview", JSON.stringify(sections)],
    enabled,
    placeholderData: keepPreviousData,
    retry: false,
    queryFn: () => unwrap(api.POST("/api/v1/seller/storefront/preview", { body: { sections } })),
  });
}

const billingKey = ["seller", "subscription"] as const;
export type Billing = Schemas["BillingOut"];

export function useBilling() {
  return useQuery({
    queryKey: billingKey,
    queryFn: () => unwrap(api.GET("/api/v1/seller/subscription")),
  });
}

/** Whatever changes premium also changes the editor and the live store. */
function useBillingCache() {
  const qc = useQueryClient();
  return async (data: Billing) => {
    qc.setQueryData(billingKey, data);
    await refreshMyStorefront().catch(() => {});
    await qc.invalidateQueries({ queryKey: key });
  };
}

export function useSubscription() {
  const update = useBillingCache();
  const subscribe = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/seller/subscription")),
    onSuccess: ({ url }) => window.location.assign(url),
  });
  const confirm = useMutation({
    mutationFn: (reference: string) =>
      unwrap(api.POST("/api/v1/seller/subscription/confirm", { body: { reference } })),
    onSuccess: update,
  });
  const cancel = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/seller/subscription/cancel")),
    onSuccess: update,
  });
  const resume = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/seller/subscription/resume")),
    onSuccess: update,
  });
  const card = useMutation({
    mutationFn: () => unwrap(api.GET("/api/v1/seller/subscription/card")),
    onSuccess: ({ url }) => window.location.assign(url),
  });
  return { subscribe, confirm, cancel, resume, card };
}

const domainKey = ["seller", "storefront-domain"] as const;
export type SellerDomain = Schemas["SellerDomain"];

export function useMyDomain() {
  return useQuery({
    queryKey: domainKey,
    queryFn: () => unwrap(api.GET("/api/v1/seller/storefront/domain")),
  });
}

export function useDomainActions() {
  const qc = useQueryClient();
  const update = async (data: SellerDomain) => {
    qc.setQueryData(domainKey, data);
    await refreshMyStorefront().catch(() => {});
    await qc.invalidateQueries({ queryKey: key });
  };
  const connect = useMutation({
    mutationFn: (hostname: string) =>
      unwrap(api.POST("/api/v1/seller/storefront/domain", { body: { hostname } })),
    onSuccess: update,
  });
  const verify = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/seller/storefront/domain/verify")),
    onSuccess: update,
  });
  const remove = useMutation({
    mutationFn: () => unwrap(api.DELETE("/api/v1/seller/storefront/domain")),
    onSuccess: update,
  });
  return { connect, verify, remove };
}
