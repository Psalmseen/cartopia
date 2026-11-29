"use client";

import { useSyncExternalStore } from "react";

/** The browser offers installation once, early: keep the event until the user asks. */
type InstallEvent = Event & { prompt: () => Promise<void> };
let deferred: InstallEvent | null = null;
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

if (typeof window !== "undefined") {
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferred = e as InstallEvent;
    emit();
  });
  window.addEventListener("appinstalled", () => {
    deferred = null;
    emit();
  });
}

export type InstallState = "installed" | "available" | "ios" | "manual";

function read(): InstallState {
  if (matchMedia("(display-mode: standalone)").matches) return "installed";
  if (deferred) return "available";
  return /iPad|iPhone|iPod/.test(navigator.userAgent) ? "ios" : "manual";
}

export function useInstall() {
  const state = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => "manual" as InstallState,
  );
  const install = async () => {
    await deferred?.prompt();
    deferred = null;
    emit();
  };
  return { state, install };
}
