"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { useHydrated } from "@/lib/hydration";
import { disablePush } from "@/lib/push";
import { flush, resetSession } from "@/lib/track";

export type Me = Schemas["MeOut"];
export type Role = Me["roles"][number];

export const meKey = ["me"] as const;

/** Current user, or null when signed out. One request: the API renews an expired access token
 *  itself and answers 200 either way, so signed-out visitors cause no 401s. */
export function useMe() {
  const hydrated = useHydrated();
  const query = useQuery({
    queryKey: meKey,
    queryFn: async (): Promise<Me | null> =>
      (await unwrap(api.GET("/api/v1/auth/session"))).user ?? null,
    staleTime: 60_000,
  });
  return hydrated ? query : { ...query, data: undefined, isPending: true as const };
}

export const hasRole = (me: Me | null | undefined, role: Role) => !!me?.roles.includes(role);

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["LoginIn"]) => unwrap(api.POST("/api/v1/auth/login", { body })),
    onSuccess: (me) => qc.setQueryData(meKey, me),
  });
}

export function useRegister() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["RegisterIn"]) =>
      unwrap(api.POST("/api/v1/auth/register", { body })),
    onSuccess: (me) => qc.setQueryData(meKey, me),
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      // Stop pushes to this device first, while we're still signed in.
      await disablePush().catch(() => {});
      await flush(); // anything still waiting belongs to this account
      return unwrap(api.POST("/api/v1/auth/logout"));
    },
    onSettled: () => {
      resetSession();
      qc.clear();
      qc.setQueryData(meKey, null);
    },
  });
}
