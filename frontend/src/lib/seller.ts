"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";
import { meKey } from "@/lib/auth";

export type SellerProfile = Schemas["SellerProfileOut"];
export type DocumentType = Schemas["DocumentType"];
export type VerificationStatus = Schemas["VerificationStatus"];
export const sellerKey = ["seller", "me"] as const;

export const DOCUMENT_LABELS: Record<DocumentType, { title: string; help: string }> = {
  government_id: {
    title: "Government-issued ID",
    help: "NIN slip, voter's card, driver's licence or international passport.",
  },
  selfie: { title: "Selfie", help: "A clear photo of your face, no sunglasses or filters." },
  cac_certificate: {
    title: "CAC certificate",
    help: "Certificate of incorporation or business name registration.",
  },
  proof_of_address: {
    title: "Proof of address",
    help: "Utility bill or bank statement from the last 3 months.",
  },
};

/** The current user's seller profile, or null if they haven't started one. */
export function useMySellerProfile(enabled = true) {
  return useQuery({
    queryKey: sellerKey,
    enabled,
    queryFn: async (): Promise<SellerProfile | null> => {
      try {
        return await unwrap(api.GET("/api/v1/sellers/me"));
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}

export function useSaveSellerProfile(exists: boolean) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["SellerProfileIn"]) =>
      unwrap(
        exists
          ? api.PATCH("/api/v1/sellers/me", { body })
          : api.POST("/api/v1/sellers/me", { body }),
      ),
    onSuccess: (profile) => {
      qc.setQueryData(sellerKey, profile);
      qc.invalidateQueries({ queryKey: meKey }); // roles now include "seller"
    },
  });
}

async function postForm(path: string, form: FormData): Promise<Response> {
  const send = () => fetch(apiUrl(path), { method: "POST", body: form, credentials: "include" });
  const res = await send();
  return res.status === 401 && (await refreshSession()) ? send() : res;
}

export function useUploadDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ docType, file }: { docType: DocumentType; file: File }) => {
      const form = new FormData();
      form.append("doc_type", docType);
      form.append("file", file);
      let res: Response;
      try {
        res = await postForm("/api/v1/sellers/me/documents", form);
      } catch {
        throw new ApiError(0, { detail: "Upload failed. Check your connection and try again." });
      }
      const body = await res.json().catch(() => undefined);
      if (!res.ok) throw new ApiError(res.status, body);
      return body as SellerProfile;
    },
    onSuccess: (profile) => qc.setQueryData(sellerKey, profile),
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (docId: string) =>
      unwrap(
        api.DELETE("/api/v1/sellers/me/documents/{doc_id}", {
          params: { path: { doc_id: docId } },
        }),
      ),
    onSuccess: (profile) => qc.setQueryData(sellerKey, profile),
  });
}

export function useSubmitApplication() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/sellers/me/submit")),
    onSuccess: (profile) => {
      qc.setQueryData(sellerKey, profile);
      qc.invalidateQueries({ queryKey: meKey });
    },
  });
}

export async function checkSlug(slug: string): Promise<boolean> {
  const { data } = await api.GET("/api/v1/sellers/slug-availability", {
    params: { query: { slug } },
  });
  return !!data?.available;
}

export function slugify(text: string) {
  return text
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 40)
    .replace(/-+$/, "");
}
