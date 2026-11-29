"use client";

import { useEffect } from "react";

import "@/lib/install"; // listen for the install prompt from the first page load

/** Registers /sw.js. Skipped in development (unless opted in) so it doesn't cache dev builds. */
export function ServiceWorkerRegister() {
  useEffect(() => {
    const enabled =
      process.env.NODE_ENV === "production" || process.env.NEXT_PUBLIC_ENABLE_SW === "true";
    if (!enabled || !("serviceWorker" in navigator)) return;
    navigator.serviceWorker
      .register("/sw.js", { scope: "/", updateViaCache: "none" })
      .catch((err) => console.error("Service worker registration failed", err));
  }, []);

  return null;
}
