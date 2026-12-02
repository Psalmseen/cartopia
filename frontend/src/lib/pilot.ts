"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

export type PlatformStatus = Schemas["PlatformStatus"];
export type Pilot = Schemas["PilotOut"];
export type Invite = Schemas["InviteOut"];

/** Public: whether checkout is paused, and whether payments are live or only a test. */
export function usePlatformStatus() {
  return useQuery({
    queryKey: ["platform", "status"],
    staleTime: 15_000,
    refetchInterval: 60_000,
    queryFn: () => unwrap(api.GET("/api/v1/platform/status")),
  });
}

export function useSignupStatus() {
  return useQuery({
    queryKey: ["sellers", "signup-status"],
    staleTime: 30_000,
    queryFn: () => unwrap(api.GET("/api/v1/sellers/signup-status")),
  });
}

export function useInviteCheck(code: string | null) {
  return useQuery({
    queryKey: ["sellers", "invite", code],
    enabled: !!code,
    queryFn: () =>
      unwrap(api.GET("/api/v1/sellers/invite/{code}", { params: { path: { code: code! } } })),
  });
}

export function usePilot() {
  return useQuery({
    queryKey: ["admin", "pilot"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/pilot")),
  });
}

export function useSetPilot() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["PilotIn"]) => unwrap(api.PUT("/api/v1/admin/pilot", { body })),
    onSuccess: (data) => {
      qc.setQueryData(["admin", "pilot"], data);
      qc.invalidateQueries({ queryKey: ["platform"] });
      qc.invalidateQueries({ queryKey: ["sellers", "signup-status"] });
    },
  });
}

export function useInvites() {
  return useQuery({
    queryKey: ["admin", "invites"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/seller-invites")),
  });
}

export function useCreateInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: Schemas["InviteIn"]) =>
      unwrap(api.POST("/api/v1/admin/seller-invites", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "invites"] }),
  });
}

export function useRevokeInvite() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST("/api/v1/admin/seller-invites/{invite_id}/revoke", {
          params: { path: { invite_id: id } },
        }),
      ),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "invites"] }),
  });
}
