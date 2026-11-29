"use client";

import { BellRing, X } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { messageOf } from "@/lib/api/errors";
import { enablePush, usePushState } from "@/lib/push";

const DISMISSED = "cartopia_push_prompt_dismissed";

const wasDismissed = () => {
  try {
    return localStorage.getItem(DISMISSED) === "1";
  } catch {
    return false;
  }
};

/** Asked where it matters (inside a chat), never on first visit (plan §5.13). */
export function PushPrompt({ name }: { name: string }) {
  const { state, refresh } = usePushState();
  const [hidden, setHidden] = useState(wasDismissed);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (state !== "off" || hidden) return null;

  return (
    <div className="bg-primary-soft text-primary-soft-foreground flex flex-wrap items-center gap-2 px-3 py-2 text-sm">
      <BellRing className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1">{error ?? `Get notified when ${name} replies.`}</span>
      <Button
        size="sm"
        loading={busy}
        onClick={async () => {
          setBusy(true);
          setError(null);
          try {
            await enablePush();
          } catch (e) {
            setError(messageOf(e));
          }
          setBusy(false);
          refresh();
        }}
      >
        Turn on
      </Button>
      <button
        aria-label="Not now"
        onClick={() => {
          setHidden(true);
          try {
            localStorage.setItem(DISMISSED, "1");
          } catch {}
        }}
      >
        <X className="size-4" />
      </button>
    </div>
  );
}
