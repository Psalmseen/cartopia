"use client";

import { MessageCircle, Search } from "lucide-react";
import Link from "next/link";
import { useDeferredValue, useState } from "react";

import { Avatar } from "@/components/chat/avatar";
import { CountBadge } from "@/components/ui/count-badge";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { hasRole, useMe } from "@/lib/auth";
import { useConversations, useUnread, type Side } from "@/lib/chat";
import { usePersona } from "@/lib/persona";
import { shortWhen } from "@/lib/time";
import { cn } from "@/lib/utils";

export function ConversationList({
  side,
  activeId,
  store,
}: {
  side: Side;
  activeId?: string;
  /** On a store's own address: only that store's conversation. */
  store?: string;
}) {
  const [query, setQuery] = useState("");
  const q = useDeferredValue(query.trim());
  const { data: all, isPending } = useConversations(side, q);
  const data = store ? all?.filter((c) => c.counterpart.slug === store) : all;
  const { data: me } = useMe();
  const { data: unread } = useUnread(!!me);
  const [, setPersona] = usePersona();

  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="border-border flex flex-col gap-3 border-b p-3">
        <h1 className="text-xl font-bold">Inbox</h1>
        {!store && hasRole(me, "seller") && (
          <div role="tablist" className="bg-surface-muted grid grid-cols-2 rounded-md p-1">
            {(
              [
                ["buying", "buyer", "Buying"],
                ["selling", "seller", "Selling"],
              ] as const
            ).map(([value, persona, label]) => (
              <button
                key={value}
                role="tab"
                aria-selected={side === value}
                onClick={() => setPersona(persona)}
                className={cn(
                  "flex items-center justify-center gap-1.5 rounded py-1.5 text-sm font-medium",
                  side === value ? "bg-surface shadow-card" : "text-muted",
                )}
              >
                {label} <CountBadge count={unread?.[value] ?? 0} />
              </button>
            ))}
          </div>
        )}
        <div className="relative">
          <Search
            className="text-muted absolute top-1/2 left-3 size-4 -translate-y-1/2"
            aria-hidden
          />
          <Input
            type="search"
            aria-label="Search messages"
            placeholder="Search messages"
            className="h-10 pl-9"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {isPending ? (
          <div className="flex justify-center p-6">
            <Spinner />
          </div>
        ) : !data?.length ? (
          <div className="flex flex-col items-center gap-2 px-6 py-12 text-center">
            <MessageCircle className="text-muted size-8" aria-hidden />
            <p className="text-muted text-sm">
              {q
                ? "No conversations match."
                : side === "selling"
                  ? "Messages from buyers will appear here."
                  : "Chat with a seller from any product page."}
            </p>
          </div>
        ) : (
          <ul aria-label="Conversations">
            {data.map((c) => (
              <li key={c.id}>
                <Link
                  href={`/inbox/${c.id}`}
                  aria-current={c.id === activeId ? "page" : undefined}
                  className={cn(
                    "border-border flex items-center gap-3 border-b px-3 py-3",
                    c.id === activeId ? "bg-primary-soft" : "hover:bg-surface-muted",
                  )}
                >
                  <Avatar name={c.counterpart.name} url={c.counterpart.logo_url} />
                  <span className="min-w-0 flex-1">
                    <span className="flex items-baseline justify-between gap-2">
                      <span className="truncate font-medium">{c.counterpart.name}</span>
                      <span className="text-muted shrink-0 text-xs">
                        {shortWhen(c.last_message_at)}
                      </span>
                    </span>
                    <span className="flex items-center justify-between gap-2">
                      <span
                        className={cn(
                          "truncate text-sm",
                          c.unread_count ? "font-semibold" : "text-muted",
                        )}
                      >
                        {c.last_message_mine && "You: "}
                        {c.last_message_preview}
                      </span>
                      <CountBadge count={c.unread_count} />
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
