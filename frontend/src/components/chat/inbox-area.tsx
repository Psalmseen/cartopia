"use client";

import { useParams } from "next/navigation";
import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";
import { ConversationList } from "@/components/chat/conversation-list";
import { PersonaShell } from "@/components/layout/persona-shell";
import { hasRole, type Me } from "@/lib/auth";
import { usePersona } from "@/lib/persona";
import { cn } from "@/lib/utils";

function Panes({ me, children }: { me: Me; children: ReactNode }) {
  const [persona] = usePersona();
  const { conversationId } = useParams<{ conversationId?: string }>();
  const selling = persona === "seller" && hasRole(me, "seller");
  return (
    <div
      className={cn(
        "mx-auto flex w-full max-w-6xl",
        // Fill the space between the header and (on phones) the tab bar.
        "h-[calc(100dvh-4rem-4.5rem-env(safe-area-inset-bottom))] md:h-[calc(100dvh-4rem)]",
        // The seller shell pads its content; the inbox goes edge to edge.
        selling && "-mx-4 -mt-6 w-auto sm:-mx-6",
      )}
    >
      <aside
        className={cn(
          "border-border bg-surface w-full shrink-0 md:block md:w-80 md:border-x",
          conversationId && "hidden",
        )}
      >
        <ConversationList side={selling ? "selling" : "buying"} activeId={conversationId} />
      </aside>
      <div
        className={cn(
          "md:border-border min-w-0 flex-1 md:border-r",
          !conversationId && "hidden md:block",
        )}
      >
        {children}
      </div>
    </div>
  );
}

export function InboxArea({ children }: { children: ReactNode }) {
  return (
    <RequireAuth>
      {(me) => (
        <PersonaShell me={me}>
          <Panes me={me}>{children}</Panes>
        </PersonaShell>
      )}
    </RequireAuth>
  );
}
