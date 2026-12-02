"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

const key = ["auth", "mfa"];

export function useMfaStatus() {
  return useQuery({ queryKey: key, queryFn: () => unwrap(api.GET("/api/v1/auth/mfa")) });
}

export function useMfaSetup() {
  return useMutation({ mutationFn: () => unwrap(api.POST("/api/v1/auth/mfa/setup")) });
}

export function useMfaEnable() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (code: string) => unwrap(api.POST("/api/v1/auth/mfa/enable", { body: { code } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
}

export function useMfaDisable() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["MfaDisableIn"]) =>
      unwrap(api.POST("/api/v1/auth/mfa/disable", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
}
