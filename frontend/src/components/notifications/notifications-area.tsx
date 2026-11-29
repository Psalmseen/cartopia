"use client";

import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";
import { PersonaShell } from "@/components/layout/persona-shell";

export function NotificationsArea({ children }: { children: ReactNode }) {
  return <RequireAuth>{(me) => <PersonaShell me={me}>{children}</PersonaShell>}</RequireAuth>;
}
