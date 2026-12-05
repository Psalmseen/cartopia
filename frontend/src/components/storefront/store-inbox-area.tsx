"use client";

import { useParams } from "next/navigation";
import type { ReactNode } from "react";

import { RequireAuth } from "@/components/auth/require-auth";
import { ConversationList } from "@/components/chat/conversation-list";
import { useHostStore } from "@/lib/host-store";
import { cn } from "@/lib/utils";

/** The shopper's conversation with this store, inside the store's frame. */
export function StoreInboxArea({ children }: { children: ReactNode }) {
  const store = useHostStore() ?? undefined;
  const { conversationId } = useParams<{ conversationId?: string }>();
  return (
    <RequireAuth>
      {() => (
        <div className="mx-auto flex h-[calc(100dvh-9rem)] min-h-96 w-full max-w-5xl md:px-4 md:py-4">
          <aside
            className={cn(
              "border-border bg-surface w-full shrink-0 md:block md:w-72 md:border",
              conversationId && "hidden",
            )}
          >
            <ConversationList side="buying" activeId={conversationId} store={store} />
          </aside>
          <div
            className={cn(
              "border-border bg-surface min-w-0 flex-1 md:border-y md:border-r",
              !conversationId && "hidden md:block",
            )}
          >
            {children}
          </div>
        </div>
      )}
    </RequireAuth>
  );
}
