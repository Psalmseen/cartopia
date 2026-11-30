"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { flush, sessionId } from "@/lib/track";

export type ProductCard = Schemas["ProductCard"];
export type SearchResult = Schemas["ProductSearchResult"];
export type SortOption = Schemas["ProductSearchResult"]["sort"];
export type Suggestion = Schemas["Suggestion"];

export type SearchFilters = {
  q?: string;
  category?: string;
  min_price?: number;
  max_price?: number;
  condition?: ("new" | "used" | "refurbished")[];
  fulfilment?: "in_stock" | "on_request";
  negotiable?: boolean;
  instalments?: boolean;
  top_rated?: boolean;
  state?: string[];
  store?: string;
  in_stock?: boolean;
  sort?: SortOption;
  page?: number;
  limit?: number;
};

export const SORT_LABELS: Record<SortOption, string> = {
  recommended: "Recommended for you",
  relevance: "Best match",
  newest: "Newest",
  price_asc: "Price: low to high",
  price_desc: "Price: high to low",
  popular: "Most popular",
  rating: "Top rated",
};

/** URL ⇄ filters. Prices travel as naira in the URL (readable, shareable) and kobo in the API. */
export function filtersFromParams(sp: URLSearchParams): SearchFilters {
  const num = (k: string) =>
    sp.get(k) && !Number.isNaN(Number(sp.get(k))) ? Number(sp.get(k)) : undefined;
  return {
    q: sp.get("q") || undefined,
    category: sp.get("category") || undefined,
    min_price: num("min") != null ? num("min")! * 100 : undefined,
    max_price: num("max") != null ? num("max")! * 100 : undefined,
    condition: sp.getAll("condition") as SearchFilters["condition"],
    fulfilment: (sp.get("fulfilment") as SearchFilters["fulfilment"]) || undefined,
    negotiable: sp.get("negotiable") === "1" || undefined,
    instalments: sp.get("instalments") === "1" || undefined,
    top_rated: sp.get("top_rated") === "1" || undefined,
    state: sp.getAll("state"),
    store: sp.get("store") || undefined,
    in_stock: sp.get("in_stock") === "1" || undefined,
    sort: (sp.get("sort") as SortOption) || undefined,
    page: num("page"),
  };
}

export function paramsFromFilters(f: SearchFilters): URLSearchParams {
  const sp = new URLSearchParams();
  if (f.q) sp.set("q", f.q);
  if (f.category) sp.set("category", f.category);
  if (f.min_price != null) sp.set("min", String(Math.round(f.min_price / 100)));
  if (f.max_price != null) sp.set("max", String(Math.round(f.max_price / 100)));
  f.condition?.forEach((c) => sp.append("condition", c));
  if (f.fulfilment) sp.set("fulfilment", f.fulfilment);
  if (f.negotiable) sp.set("negotiable", "1");
  if (f.instalments) sp.set("instalments", "1");
  if (f.top_rated) sp.set("top_rated", "1");
  f.state?.forEach((s) => sp.append("state", s));
  if (f.store) sp.set("store", f.store);
  if (f.in_stock) sp.set("in_stock", "1");
  if (f.sort) sp.set("sort", f.sort);
  if (f.page && f.page > 1) sp.set("page", String(f.page));
  return sp;
}

export function useProductSearch(filters: SearchFilters, enabled = true) {
  return useQuery({
    queryKey: ["market", "search", filters],
    enabled,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products", {
          params: {
            query: {
              ...filters,
              condition: filters.condition?.length ? filters.condition : undefined,
              state: filters.state?.length ? filters.state : undefined,
            },
            header: { "x-session-id": sessionId() },
          },
        }),
      ),
  });
}

export function useSuggestions(q: string, store?: string) {
  const term = q.trim();
  return useQuery({
    queryKey: ["market", "suggest", term, store],
    enabled: term.length >= 2,
    staleTime: 60_000,
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(api.GET("/api/v1/search/suggest", { params: { query: { q: term, store } } })),
  });
}

export function useRecentlyViewed() {
  return useQuery({
    queryKey: ["market", "recent"],
    staleTime: 0,
    queryFn: async () => {
      await flush();
      return unwrap(
        api.GET("/api/v1/recently-viewed", {
          params: { query: { session_id: sessionId(), limit: 12 } },
        }),
      );
    },
  });
}

export function useCategoryPage(slug: string) {
  return useQuery({
    queryKey: ["market", "category", slug],
    staleTime: 60 * 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/categories/{slug}", { params: { path: { slug } } })),
  });
}

export function usePublicProduct(slug: string, initial: Schemas["PublicProductOut"]) {
  // Server-rendered page is cached for ~1 minute; refresh in the browser because prices change often.
  return useQuery({
    queryKey: ["market", "product", slug],
    initialData: initial,
    initialDataUpdatedAt: 0,
    queryFn: () => unwrap(api.GET("/api/v1/products/{slug}", { params: { path: { slug } } })),
  });
}
