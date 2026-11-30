"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Store } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useLayoutEffect, useRef, useState } from "react";

import { Avatar } from "@/components/chat/avatar";
import { Composer, type Subject } from "@/components/chat/composer";
import { MessageBubble } from "@/components/chat/message-bubble";
import { ThreadMenu } from "@/components/chat/thread-menu";
import { PushPrompt } from "@/components/notifications/push-prompt";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { PageSpinner } from "@/components/ui/spinner";
import { api } from "@/lib/api/client";
import { messageOf, unwrap } from "@/lib/api/errors";
import { markRead, useConversation, useMessages } from "@/lib/chat";
import { followsNewest } from "@/lib/follow-scroll";
import { usePersona } from "@/lib/persona";
import { useIsTyping } from "@/lib/realtime";
import { storefrontUrl } from "@/lib/storefront-host";
import { dayLabel, lastSeen } from "@/lib/time";

function useSubject(): [Subject | null, () => void] {
  const slug = useSearchParams().get("product");
  const router = useRouter();
  const [done, setDone] = useState<string | null>(null);
  const { data } = useQuery({
    queryKey: ["chat", "subject", slug],
    enabled: !!slug,
    queryFn: () =>
      unwrap(api.GET("/api/v1/products/{slug}", { params: { path: { slug: slug! } } })),
  });
  const subject =
    data && slug !== done && data.variants.length
      ? {
          slug: data.slug,
          title: data.title,
          price: Math.min(...data.variants.map((v) => v.price)),
        }
      : null;
  return [
    subject,
    () => {
      setDone(slug);
      router.replace(window.location.pathname, { scroll: false });
    },
  ];
}

export function Thread({ id }: { id: string }) {
  const { data: c, error } = useConversation(id);
  const messages = useMessages(id);
  const typing = useIsTyping(id);
  const [subject, clearSubject] = useSubject();
  const [, setPersona] = usePersona();
  const scroller = useRef<HTMLDivElement>(null);
  const items = messages.data?.items ?? [];
  const newest = items.at(-1)?.id;
  const oldest = items[0]?.id;

  // A deep link (e.g. from a notification) switches to the matching persona.
  const wanted = c ? (c.side === "selling" ? "seller" : "buyer") : null;
  useEffect(() => {
    if (wanted) setPersona(wanted);
    // Only when the conversation changes; the user can still switch afterwards.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id, wanted]);

  // Stick to the newest message; keep position when earlier ones are loaded.
  const fromBottom = useRef(0);
  const pinned = useRef(true); // false once the reader scrolls up
  const lastTop = useRef(0);
  function scrollToNewest(el: HTMLDivElement) {
    el.scrollTop = el.scrollHeight;
    lastTop.current = el.scrollTop;
  }
  useLayoutEffect(() => {
    pinned.current = true;
    if (scroller.current) scrollToNewest(scroller.current);
  }, [newest]);
  // Photos loading, the typing line or a banner appearing all change the height afterwards.
  const ready = !!c && !messages.isPending;
  useEffect(() => {
    const el = scroller.current;
    if (!el) return;
    const observer = new ResizeObserver(() => {
      if (pinned.current) scrollToNewest(el);
    });
    observer.observe(el);
    if (el.firstElementChild) observer.observe(el.firstElementChild);
    return () => observer.disconnect();
  }, [ready]);
  useLayoutEffect(() => {
    const el = scroller.current;
    if (el && fromBottom.current) el.scrollTop = el.scrollHeight - fromBottom.current;
    fromBottom.current = 0;
  }, [oldest]);

  // Mark as read while the thread is actually on screen.
  const lastRead = c?.my_last_read_id;
  useEffect(() => {
    if (!newest || lastRead === undefined || newest <= lastRead) return;
    const mark = () => {
      if (document.visibilityState === "visible") markRead(id, newest).catch(() => {});
    };
    mark();
    document.addEventListener("visibilitychange", mark);
    return () => document.removeEventListener("visibilitychange", mark);
  }, [id, newest, lastRead]);

  if (error)
    return (
      <Alert tone="danger" className="m-4">
        {messageOf(error)}
      </Alert>
    );
  if (!c || messages.isPending) return <PageSpinner />;

  const lastOwn = [...items].reverse().find((m) => m.mine)?.id;

  return (
    <section
      aria-label={`Chat with ${c.counterpart.name}`}
      className="flex h-full min-h-0 flex-col"
    >
      <header className="border-border bg-surface flex items-center gap-2 border-b px-2 py-2">
        <Link href="/inbox" aria-label="Back to inbox" className="p-2 md:hidden">
          <ArrowLeft className="size-5" aria-hidden />
        </Link>
        <Avatar name={c.counterpart.name} url={c.counterpart.logo_url} />
        <div className="min-w-0 flex-1">
          <h2 className="truncate font-semibold">{c.counterpart.name}</h2>
          <p className="text-muted truncate text-xs" aria-live="polite">
            {typing ? "typing…" : c.online ? "Online" : lastSeen(c.last_seen_at)}
          </p>
        </div>
        {c.counterpart.slug && (
          <a
            href={storefrontUrl(c.counterpart.slug)}
            aria-label="Visit store"
            className="hover:bg-surface-muted rounded-md p-2"
          >
            <Store className="size-5" aria-hidden />
          </a>
        )}
        <ThreadMenu conversation={c} />
      </header>
      <PushPrompt name={c.counterpart.name} />

      <div
        ref={scroller}
        data-testid="thread-scroll"
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = followsNewest(el, lastTop.current, pinned.current);
          lastTop.current = el.scrollTop;
        }}
        className="bg-background min-h-0 flex-1 overflow-y-auto"
      >
        <div className="px-3 py-4">
          {messages.data?.has_more && (
            <div className="mb-3 flex justify-center">
              <Button
                size="sm"
                variant="secondary"
                loading={messages.loadOlder.isPending}
                onClick={() => {
                  const el = scroller.current!;
                  fromBottom.current = el.scrollHeight - el.scrollTop;
                  messages.loadOlder.mutate();
                }}
              >
                Load earlier messages
              </Button>
            </div>
          )}
          {!items.length && (
            <p className="text-muted py-8 text-center text-sm">
              Say hello. Ask about availability, size or delivery.
            </p>
          )}
          <ol aria-label="Messages" className="flex flex-col gap-2">
            {items.map((m, i) => {
              const label = dayLabel(m.created_at);
              const newDay = i === 0 || dayLabel(items[i - 1].created_at) !== label;
              return [
                newDay && (
                  <li
                    key={`day-${m.id}`}
                    className="text-muted my-1 text-center text-xs font-medium"
                  >
                    {label}
                  </li>
                ),
                <MessageBubble
                  key={m.id}
                  message={m}
                  own={m.mine}
                  seen={m.id === lastOwn && m.id <= c.their_last_read_id}
                  side={c.side}
                />,
              ];
            })}
          </ol>
          {typing && <p className="text-muted mt-2 text-sm">{c.counterpart.name} is typing…</p>}
        </div>
      </div>

      {c.blocked ? (
        <p className="border-border bg-surface text-muted border-t p-4 text-center text-sm">
          {c.blocked_by_me
            ? "You blocked this conversation. Unblock it from the menu to send messages."
            : "You can't send messages in this conversation."}
        </p>
      ) : (
        <Composer conversationId={id} subject={subject} onSubjectDone={clearSubject} />
      )}
    </section>
  );
}
