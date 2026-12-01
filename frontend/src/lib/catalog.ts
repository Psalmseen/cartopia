"use client";

import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";

export type Product = Schemas["ProductOut"];
export type ProductInput = Schemas["ProductIn"];
export type ProductListItem = Schemas["ProductListItem"];
export type ProductStatus = Schemas["ProductStatus"];
export type Variant = Schemas["VariantOut"];
export type CategoryNode = Schemas["CategoryNode"];

const productsKey = ["seller", "products"] as const;
const productKey = (id: string) => ["seller", "product", id] as const;

export function useCategories() {
  return useQuery({
    queryKey: ["categories"],
    queryFn: () => unwrap(api.GET("/api/v1/categories")),
    staleTime: 60 * 60_000,
  });
}

export function useSellerProducts(status: ProductStatus | null, q: string) {
  return useQuery({
    queryKey: [...productsKey, status, q],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/products", {
          params: { query: { status: status ?? undefined, q: q || undefined } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useSellerProduct(id: string) {
  return useQuery({
    queryKey: productKey(id),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/products/{product_id}", { params: { path: { product_id: id } } }),
      ),
  });
}

/** Several of the seller's products by id, sharing the cache with each product's own page. */
export function useSellerProductsById(ids: string[]) {
  return useQueries({
    queries: ids.map((id) => ({
      queryKey: productKey(id),
      queryFn: () =>
        unwrap(
          api.GET("/api/v1/seller/products/{product_id}", { params: { path: { product_id: id } } }),
        ),
    })),
    combine: (results) => ({
      products: results.flatMap((r) => (r.data ? [r.data] : [])),
      loading: results.some((r) => r.isPending),
    }),
  });
}

function useProductCache() {
  const qc = useQueryClient();
  return (product: Product) => {
    qc.setQueryData(productKey(product.id), product);
    qc.invalidateQueries({ queryKey: productsKey });
  };
}

export function useSaveProduct(id?: string) {
  const update = useProductCache();
  return useMutation({
    mutationFn: (body: ProductInput) =>
      unwrap(
        id
          ? api.PUT("/api/v1/seller/products/{product_id}", {
              params: { path: { product_id: id } },
              body,
            })
          : api.POST("/api/v1/seller/products", { body }),
      ),
    onSuccess: update,
  });
}

export function useProductStatus(id: string) {
  const update = useProductCache();
  return useMutation({
    mutationFn: (action: "publish" | "unpublish" | "archive") => {
      const params = { params: { path: { product_id: id } } };
      return unwrap(
        action === "publish"
          ? api.POST("/api/v1/seller/products/{product_id}/publish", params)
          : action === "unpublish"
            ? api.POST("/api/v1/seller/products/{product_id}/unpublish", params)
            : api.POST("/api/v1/seller/products/{product_id}/archive", params),
      );
    },
    onSuccess: update,
  });
}

export function useDeleteProduct() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.DELETE("/api/v1/seller/products/{product_id}", {
          params: { path: { product_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: productsKey }),
  });
}

export async function uploadProductImage(id: string, file: File): Promise<Product> {
  const form = new FormData();
  form.append("file", file);
  const send = () =>
    fetch(apiUrl(`/api/v1/seller/products/${id}/images`), {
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
  return body as Product;
}

export function useUploadProductImage(id: string) {
  const update = useProductCache();
  return useMutation({
    mutationFn: (file: File) => uploadProductImage(id, file),
    onSuccess: update,
  });
}

export function useImageActions(id: string) {
  const update = useProductCache();
  const remove = useMutation({
    mutationFn: (imageId: string) =>
      unwrap(
        api.DELETE("/api/v1/seller/products/{product_id}/images/{image_id}", {
          params: { path: { product_id: id, image_id: imageId } },
        }),
      ),
    onSuccess: update,
  });
  const reorder = useMutation({
    mutationFn: (imageIds: string[]) =>
      unwrap(
        api.PUT("/api/v1/seller/products/{product_id}/images/order", {
          params: { path: { product_id: id } },
          body: { image_ids: imageIds },
        }),
      ),
    onSuccess: update,
  });
  return { remove, reorder };
}

export function useQuickPrice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      variantId,
      price,
      compareAt,
    }: {
      variantId: string;
      price: number;
      compareAt?: number | null;
    }) =>
      unwrap(
        api.PATCH("/api/v1/seller/variants/{variant_id}/price", {
          params: { path: { variant_id: variantId } },
          body: { price, compare_at_price: compareAt ?? null },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller"] }),
  });
}

export function useQuickStock() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ variantId, stock }: { variantId: string; stock: number }) =>
      unwrap(
        api.PATCH("/api/v1/seller/variants/{variant_id}/stock", {
          params: { path: { variant_id: variantId } },
          body: { stock_quantity: stock },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller"] }),
  });
}

export function useBulkPrice() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["BulkPriceIn"]) =>
      unwrap(api.POST("/api/v1/seller/variants/bulk-price", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["seller"] }),
  });
}

export function usePriceHistory(variantId: string | null) {
  return useQuery({
    queryKey: ["seller", "price-history", variantId],
    enabled: !!variantId,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/seller/variants/{variant_id}/price-history", {
          params: { path: { variant_id: variantId! } },
        }),
      ),
  });
}

export const STATUS_LABEL: Record<ProductStatus, string> = {
  draft: "Draft",
  active: "Live",
  archived: "Archived",
};
