"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, type Schemas } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";
import { unreadKey } from "@/lib/chat";

export type Notification = Schemas["NotificationOut"];
export type Preferences = Schemas["Preferences"]["preferences"];

/** The signed-in shopper's notifications, or with `store`, only those about that store. */
export function useNotifications(store?: string, enabled = true) {
  return useQuery({
    queryKey: ["notifications", "list", store ?? null],
    enabled,
    queryFn: () => unwrap(api.GET("/api/v1/me/notifications", { params: { query: { store } } })),
  });
}

export function useMarkNotificationsRead(store?: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: string[]) =>
      unwrap(
        api.POST("/api/v1/me/notifications/read", {
          body: { ids: ids ?? null, store: ids ? null : (store ?? null) },
        }),
      ),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["notifications"] });
      qc.invalidateQueries({ queryKey: unreadKey });
    },
  });
}

export function usePreferences() {
  const qc = useQueryClient();
  const key = ["notifications", "preferences"];
  const query = useQuery({
    queryKey: key,
    queryFn: () => unwrap(api.GET("/api/v1/me/notification-preferences")),
  });
  const save = useMutation({
    mutationFn: (preferences: Preferences) =>
      unwrap(api.PUT("/api/v1/me/notification-preferences", { body: { preferences } })),
    onSuccess: (data) => qc.setQueryData(key, data),
  });
  return { ...query, save };
}
