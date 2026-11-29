"use client";

import { useSyncExternalStore } from "react";

/** Selling / Shopping mode (plan §3). A cookie so `proxy.ts` can route `/` for sellers. */
export type Persona = "buyer" | "seller";
export const PERSONA_COOKIE = "cartopia_persona";

const listeners = new Set<() => void>();

function read(): Persona {
  const match = document.cookie.match(new RegExp(`(?:^|; )${PERSONA_COOKIE}=(buyer|seller)`));
  return (match?.[1] as Persona) ?? "buyer";
}

export function setPersona(persona: Persona) {
  document.cookie = `${PERSONA_COOKIE}=${persona}; path=/; max-age=31536000; samesite=lax`;
  listeners.forEach((l) => l());
}

export function usePersona(): [Persona, (p: Persona) => void] {
  const persona = useSyncExternalStore(
    (cb) => {
      listeners.add(cb);
      return () => listeners.delete(cb);
    },
    read,
    () => "buyer" as Persona,
  );
  return [persona, setPersona];
}
