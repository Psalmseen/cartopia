"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";

import { api, apiUrl, refreshSession, type Schemas } from "@/lib/api/client";
import { ApiError, unwrap } from "@/lib/api/errors";
import { useHydrated } from "@/lib/hydration";

export type Side = Schemas["ConversationSummary"]["side"];
export type Conversation = Schemas["ConversationSummary"];
export type ConversationDetail = Schemas["ConversationDetail"];
export type Message = Schemas["MessageOut"];
export type MessagePage = Schemas["MessagePage"];

export const chatKeys = {
  all: ["chat"] as const,
  lists: ["chat", "list"] as const,
  detail: (id: string) => ["chat", "detail", id] as const,
  messages: (id: string) => ["chat", "messages", id] as const,
};
export const unreadKey = ["unread"] as const;

const path = (conversationId: string) => ({ path: { conversation_id: conversationId } });

export function useConversations(side: Side, q: string) {
  return useQuery({
    queryKey: [...chatKeys.lists, side, q],
    placeholderData: keepPreviousData,
    queryFn: () =>
      unwrap(api.GET("/api/v1/conversations", { params: { query: { side, q: q || undefined } } })),
  });
}

export function useConversation(id: string) {
  return useQuery({
    queryKey: chatKeys.detail(id),
    refetchInterval: 30_000, // keeps "online / last seen" fresh
    queryFn: () => unwrap(api.GET("/api/v1/conversations/{conversation_id}", { params: path(id) })),
  });
}

/** Merge messages by id, keeping them in order. */
export function mergeMessages(current: Message[], incoming: Message[]): Message[] {
  const byId = new Map(current.map((m) => [m.id, m]));
  incoming.forEach((m) => byId.set(m.id, m));
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export function addMessage(qc: QueryClient, conversationId: string, message: Message) {
  qc.setQueryData<MessagePage>(chatKeys.messages(conversationId), (page) =>
    page ? { ...page, items: mergeMessages(page.items, [message]) } : page,
  );
}

const fetchMessages = (id: string, query: { before?: number; after?: number }) =>
  unwrap(
    api.GET("/api/v1/conversations/{conversation_id}/messages", {
      params: { ...path(id), query },
    }),
  );

/** The newest page first; later refetches only ask for what was missed (e.g. after a
 *  reconnect), so earlier history that was loaded stays. */
export function useMessages(id: string) {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: chatKeys.messages(id),
    refetchOnMount: "always",
    queryFn: async (): Promise<MessagePage> => {
      const cached = qc.getQueryData<MessagePage>(chatKeys.messages(id));
      const last = cached?.items.at(-1);
      if (!cached || !last) return fetchMessages(id, {});
      const missed = await fetchMessages(id, { after: last.id });
      const latest = qc.getQueryData<MessagePage>(chatKeys.messages(id)) ?? cached;
      return { ...latest, items: mergeMessages(latest.items, missed.items) };
    },
  });
  const older = useMutation({
    mutationFn: () => fetchMessages(id, { before: query.data!.items[0].id }),
    onSuccess: (page) =>
      qc.setQueryData<MessagePage>(chatKeys.messages(id), (current) =>
        current
          ? { has_more: page.has_more, items: mergeMessages(current.items, page.items) }
          : page,
      ),
  });
  return { ...query, loadOlder: older };
}

function useAfterSend(id: string) {
  const qc = useQueryClient();
  return (message: Message) => {
    addMessage(qc, id, message);
    // A product card may have been added just before it.
    qc.invalidateQueries({ queryKey: chatKeys.messages(id) });
    qc.invalidateQueries({ queryKey: chatKeys.lists });
  };
}

export function useSendMessage(id: string) {
  const done = useAfterSend(id);
  return useMutation({
    mutationFn: (body: Schemas["MessageIn"]) =>
      unwrap(
        api.POST("/api/v1/conversations/{conversation_id}/messages", { params: path(id), body }),
      ),
    onSuccess: done,
  });
}

export function useSendImage(id: string) {
  const done = useAfterSend(id);
  return useMutation({
    mutationFn: async (file: File) => {
      const form = new FormData();
      form.append("client_id", crypto.randomUUID());
      form.append("file", file);
      const send = () =>
        fetch(apiUrl(`/api/v1/conversations/${id}/images`), {
          method: "POST",
          body: form,
          credentials: "include",
        });
      let res: Response;
      try {
        res = await send();
        if (res.status === 401 && (await refreshSession())) res = await send();
      } catch {
        throw new ApiError(0, { detail: "Couldn't send the photo. Check your connection." });
      }
      const body = await res.json().catch(() => undefined);
      if (!res.ok) throw new ApiError(res.status, body);
      return body as Message;
    },
    onSuccess: done,
  });
}

export const markRead = (id: string, lastMessageId: number) =>
  unwrap(
    api.POST("/api/v1/conversations/{conversation_id}/read", {
      params: path(id),
      body: { last_message_id: lastMessageId },
    }),
  );

export function useBlock(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (block: boolean) => {
      const options = { params: path(id) };
      return unwrap(
        block
          ? api.POST("/api/v1/conversations/{conversation_id}/block", options)
          : api.DELETE("/api/v1/conversations/{conversation_id}/block", options),
      );
    },
    onSuccess: (detail) => qc.setQueryData(chatKeys.detail(id), detail),
  });
}

export function useReport(id: string) {
  return useMutation({
    mutationFn: (reason: string) =>
      unwrap(
        api.POST("/api/v1/conversations/{conversation_id}/report", {
          params: path(id),
          body: { reason },
        }),
      ),
  });
}

export function useUnread(enabled: boolean) {
  const hydrated = useHydrated();
  const query = useQuery({
    queryKey: unreadKey,
    enabled,
    refetchInterval: 60_000, // fallback when the live connection is down
    queryFn: () => unwrap(api.GET("/api/v1/me/unread")),
  });
  return { data: hydrated ? query.data : undefined };
}
