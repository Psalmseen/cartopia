"use client";

import type { Schemas } from "@/lib/api/client";
import { env } from "@/lib/env";

/** Buyer footprint tracking (plan §5.2, T0): batched, fire-and-forget, never blocks the UI. */
type TrackEvent = Schemas["EventIn"];
const SID_KEY = "cartopia_sid";
const queue: TrackEvent[] = [];
let timer: ReturnType<typeof setTimeout> | null = null;

export function sessionId(): string {
  try {
    let sid = localStorage.getItem(SID_KEY);
    if (!sid) {
      sid = crypto.randomUUID();
      localStorage.setItem(SID_KEY, sid);
    }
    return sid;
  } catch {
    return "00000000-0000-4000-8000-000000000000";
  }
}

export function flush() {
  if (timer) clearTimeout(timer);
  timer = null;
  if (!queue.length) return;
  const events = queue.splice(0, 50);
  fetch(`${env.apiUrl}/api/v1/events`, {
    method: "POST",
    credentials: "include",
    keepalive: true, // still delivered if the tab is closing
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ session_id: sessionId(), events }),
  }).catch(() => {});
  if (queue.length) flush();
}

export function track(event: TrackEvent) {
  if (typeof window === "undefined") return;
  queue.push(event);
  if (queue.length >= 20) flush();
  else timer ??= setTimeout(flush, 4000);
}

if (typeof window !== "undefined") {
  document.addEventListener(
    "visibilitychange",
    () => document.visibilityState === "hidden" && flush(),
  );
}
