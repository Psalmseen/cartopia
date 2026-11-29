"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api/client";
import { unwrap } from "@/lib/api/errors";

/** Web Push for this device (plan §5.13). */
export const pushSupported = () =>
  typeof window !== "undefined" &&
  "serviceWorker" in navigator &&
  "PushManager" in window &&
  "Notification" in window;

function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const base64 = base64url.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), "="));
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

async function registration() {
  if (!(await navigator.serviceWorker.getRegistration("/"))) {
    await navigator.serviceWorker.register("/sw.js", { scope: "/", updateViaCache: "none" });
  }
  return navigator.serviceWorker.ready;
}

const currentSubscription = async () =>
  (await navigator.serviceWorker.getRegistration("/"))?.pushManager.getSubscription() ?? null;

async function save(subscription: PushSubscription) {
  const { endpoint, keys } = subscription.toJSON();
  await unwrap(
    api.POST("/api/v1/me/push-subscriptions", {
      body: { endpoint: endpoint!, keys: { p256dh: keys!.p256dh, auth: keys!.auth } },
    }),
  );
}

/** Ask permission (must follow a click) and register this device. */
export async function enablePush(): Promise<void> {
  if (!pushSupported()) throw new Error("This browser doesn't support notifications.");
  const { public_key } = await unwrap(api.GET("/api/v1/push/public-key"));
  if (!public_key) throw new Error("Push notifications aren't set up on this server yet.");
  if ((await Notification.requestPermission()) !== "granted") {
    throw new Error("Notifications are blocked. Allow them in your browser's site settings.");
  }
  const sw = await registration();
  const subscription =
    (await sw.pushManager.getSubscription()) ??
    (await sw.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: keyBytes(public_key),
    }));
  await save(subscription);
}

/** Stop pushes to this device, e.g. on sign-out so the next person doesn't receive them. */
export async function disablePush(): Promise<void> {
  if (!pushSupported()) return;
  const subscription = await currentSubscription();
  if (!subscription) return;
  await api.POST("/api/v1/me/push-subscriptions/remove", {
    body: { endpoint: subscription.endpoint },
  });
  await subscription.unsubscribe();
}

/** Re-register an existing subscription after sign-in, so it follows the current account. */
export async function syncPush(): Promise<void> {
  if (!pushSupported() || Notification.permission !== "granted") return;
  const subscription = await currentSubscription();
  if (subscription) await save(subscription);
}

export type PushState = "loading" | "unsupported" | "off" | "on" | "blocked";

export function usePushState() {
  const [state, setState] = useState<PushState>("loading");
  const refresh = useCallback(async () => {
    if (!pushSupported()) return setState("unsupported");
    if (Notification.permission === "denied") return setState("blocked");
    const subscribed = Notification.permission === "granted" && !!(await currentSubscription());
    setState(subscribed ? "on" : "off");
  }, []);
  useEffect(() => {
    const timer = setTimeout(refresh, 0);
    return () => clearTimeout(timer);
  }, [refresh]);
  return { state, refresh };
}
