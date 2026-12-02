"use client";

import { MfaPanel } from "@/components/admin/mfa-panel";

export default function SecurityPage() {
  return (
    <div className="mx-auto flex max-w-xl flex-col gap-5">
      <h1 className="text-2xl font-bold tracking-tight">Security</h1>
      <MfaPanel />
    </div>
  );
}
