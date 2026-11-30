"use client";

import type { Schemas } from "@/lib/api/client";
import { env } from "@/lib/env";

/** Buyer footprint tracking (plan §5.2, T0): batched, fire-and-forget, never blocks the UI. */
type TrackEvent = Schemas["EventIn"];
const SID_KEY = "cartopia_sid";
const queue: TrackEvent[] = [];
let timer: ReturnType<typeof setTimeout> | null = null;
let delivering: Promise<unknown> = Promise.resolve();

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

/** Send what's waiting. Resolves once everything sent so far has been received (or failed). */
export function flush(): Promise<unknown> {
  if (timer) clearTimeout(timer);
  timer = null;
  while (queue.length) {
    const events = queue.splice(0, 50);
    const sent = fetch(`${env.apiUrl}/api/v1/events`, {
      method: "POST",
      credentials: "include",
      keepalive: true, // still delivered if the tab is closing
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ session_id: sessionId(), events }),
    }).catch(() => {});
    delivering = Promise.all([delivering, sent]);
  }
  return delivering;
}

/** Drop anything not yet sent (the shopper cleared their history or turned tracking off). */
export function discardQueue() {
  if (timer) clearTimeout(timer);
  timer = null;
  queue.length = 0;
}

/** A new visitor id, so the next person on this browser starts with a clean slate. */
export function resetSession() {
  discardQueue();
  try {
    localStorage.removeItem(SID_KEY);
  } catch {
    // Storage is unavailable: there was nothing to forget.
  }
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
